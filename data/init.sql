-- OpsPilot seed schema. Runs once, on first boot, via
-- /docker-entrypoint-initdb.d/001_init.sql (see docker-compose.yml).
-- To re-seed from scratch: docker compose down -v && docker compose up --build

CREATE EXTENSION IF NOT EXISTS vector;

-- ---------------------------------------------------------------------------
-- Core operations tables (the only tables the SQL agent may read)
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS services (
    id         SERIAL PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE,
    tier       TEXT NOT NULL CHECK (tier IN ('tier-1', 'tier-2')),
    owner      TEXT NOT NULL,
    region     TEXT NOT NULL DEFAULT 'ap-mumbai-1',
    status     TEXT NOT NULL DEFAULT 'healthy'
               CHECK (status IN ('healthy', 'degraded', 'down', 'maintenance')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS incidents (
    id          SERIAL PRIMARY KEY,
    service_id  INTEGER NOT NULL REFERENCES services (id),
    severity    TEXT NOT NULL CHECK (severity IN ('SEV-1', 'SEV-2', 'SEV-3')),
    title       TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'investigating'
                CHECK (status IN ('investigating', 'identified', 'monitoring', 'resolved')),
    started_at  TIMESTAMPTZ NOT NULL,
    resolved_at TIMESTAMPTZ,
    summary     TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS sla_targets (
    id                  SERIAL PRIMARY KEY,
    service_id          INTEGER NOT NULL UNIQUE REFERENCES services (id),
    tier                TEXT NOT NULL CHECK (tier IN ('tier-1', 'tier-2')),
    availability_target NUMERIC(5, 2) NOT NULL,  -- percent, e.g. 99.95
    response_minutes    INTEGER NOT NULL,        -- first-response target
    resolution_minutes  INTEGER NOT NULL         -- resolution target
);

CREATE TABLE IF NOT EXISTS deployments (
    id          SERIAL PRIMARY KEY,
    service_id  INTEGER NOT NULL REFERENCES services (id),
    version     TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('success', 'failed', 'rolled_back', 'in_progress')),
    deployed_at TIMESTAMPTZ NOT NULL,
    deployed_by TEXT NOT NULL,
    notes       TEXT NOT NULL DEFAULT ''
);

-- ---------------------------------------------------------------------------
-- RAG document store (populated by the backend indexer from docs/)
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS documents (
    id          SERIAL PRIMARY KEY,
    source      TEXT NOT NULL,           -- e.g. incident-runbook.md
    page        INTEGER NOT NULL,        -- 1-based section number in the file
    chunk_index INTEGER NOT NULL,
    content     TEXT NOT NULL,
    embedding   vector(1536) NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (source, chunk_index)
);

CREATE INDEX IF NOT EXISTS documents_embedding_idx
    ON documents USING hnsw (embedding vector_cosine_ops);

-- ---------------------------------------------------------------------------
-- Seed data. SLA numbers here are the source of truth and are mirrored
-- verbatim in docs/sla-escalation-policy.md:
--   tier-1: 99.95% availability, 15-minute first response, 240-minute (4h) resolution
--   tier-2: 99.90% availability, 60-minute first response, 480-minute (8h) resolution
-- ---------------------------------------------------------------------------

INSERT INTO services (name, tier, owner, region, status) VALUES
    ('checkout-api',        'tier-1', 'payments-team',  'ap-mumbai-1', 'degraded'),
    ('auth-service',        'tier-1', 'identity-team',  'ap-mumbai-1', 'healthy'),
    ('billing-api',         'tier-1', 'payments-team',  'ap-mumbai-1', 'healthy'),
    ('search-index',        'tier-2', 'discovery-team', 'ap-mumbai-1', 'healthy'),
    ('notifications-worker','tier-2', 'platform-team',  'ap-mumbai-1', 'healthy')
ON CONFLICT (name) DO NOTHING;

INSERT INTO sla_targets (service_id, tier, availability_target, response_minutes, resolution_minutes)
SELECT id, tier,
       CASE tier WHEN 'tier-1' THEN 99.95 ELSE 99.90 END,
       CASE tier WHEN 'tier-1' THEN 15    ELSE 60    END,
       CASE tier WHEN 'tier-1' THEN 240   ELSE 480   END
FROM services
ON CONFLICT (service_id) DO NOTHING;

INSERT INTO incidents (service_id, severity, title, status, started_at, resolved_at, summary)
SELECT s.id, v.severity, v.title, v.status, v.started_at, v.resolved_at, v.summary
FROM (VALUES
    ('checkout-api', 'SEV-1', 'Checkout payment timeouts above 30%',
     'resolved', now() - interval '9 days', now() - interval '9 days' + interval '96 minutes',
     'Payment gateway connection pool exhausted after deploy v2.4.2; rolled back and pool limits raised.'),
    ('checkout-api', 'SEV-2', 'Elevated checkout 5xx rate (4.1%)',
     'investigating', now() - interval '3 hours', NULL,
     'Intermittent upstream resets from the payment gateway; error budget burn is being watched.'),
    ('auth-service', 'SEV-2', 'Token refresh latency p95 above 2s',
     'resolved', now() - interval '5 days', now() - interval '5 days' + interval '3 hours',
     'Redis cache stampede after key expiry; added request coalescing and jittered TTLs.'),
    ('search-index', 'SEV-3', 'Stale search results up to 20 minutes behind',
     'resolved', now() - interval '2 days', now() - interval '2 days' + interval '5 hours',
     'Indexer consumer lag during a bulk catalogue import; lag cleared after scaling consumers.'),
    ('notifications-worker', 'SEV-3', 'Email notifications delayed by 45 minutes',
     'monitoring', now() - interval '26 hours', NULL,
     'SMTP provider throttling; queue draining, delivery latency back under 5 minutes.')
) AS v (service_name, severity, title, status, started_at, resolved_at, summary)
JOIN services s ON s.name = v.service_name
WHERE NOT EXISTS (SELECT 1 FROM incidents i WHERE i.title = v.title);

INSERT INTO deployments (service_id, version, status, deployed_at, deployed_by, notes)
SELECT s.id, v.version, v.status, v.deployed_at, v.deployed_by, v.notes
FROM (VALUES
    ('checkout-api', 'v2.4.1', 'success',     now() - interval '12 days', 'chris',
     'Idempotency keys for payment retries.'),
    ('checkout-api', 'v2.4.2', 'rolled_back', now() - interval '9 days',  'chris',
     'Rolled back within 40 minutes: payment timeouts (SEV-1). See rollback-deployment-policy.md.'),
    ('checkout-api', 'v2.4.3', 'success',     now() - interval '8 days',  'priyal',
     'Re-release of v2.4.2 with fixed connection-pool limits and a canary stage.'),
    ('auth-service', 'v1.9.0', 'success',     now() - interval '6 days',  'priyal',
     'Refresh-token rotation and device session list.'),
    ('search-index', 'v3.2.0', 'success',     now() - interval '4 days',  'chris',
     'Synonym expansion for catalogue search.'),
    ('billing-api',  'v1.4.0', 'success',     now() - interval '1 day',   'chris',
     'GST invoice numbering fix.')
) AS v (service_name, version, status, deployed_at, deployed_by, notes)
JOIN services s ON s.name = v.service_name
WHERE NOT EXISTS (
    SELECT 1 FROM deployments d WHERE d.service_id = s.id AND d.version = v.version
);

-- ---------------------------------------------------------------------------
-- Read-only role for the SQL agent: SELECT on the 4 ops tables only.
-- No writes, no DDL, no access to documents or any future table.
-- The password below is a local-development placeholder only; change it
-- (and DATABASE_URL_RO in .env) before exposing the stack anywhere.
-- ---------------------------------------------------------------------------

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'opspilot_ro') THEN
        CREATE ROLE opspilot_ro LOGIN PASSWORD 'opspilot_ro_dev_only';
    END IF;
END
$$;

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM opspilot_ro;
GRANT CONNECT ON DATABASE opspilot TO opspilot_ro;
GRANT USAGE ON SCHEMA public TO opspilot_ro;
GRANT SELECT ON services, incidents, sla_targets, deployments TO opspilot_ro;
