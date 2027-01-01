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
    region     TEXT NOT NULL DEFAULT 'ap-south-1',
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
-- Seed data: NovaPay Core Platform (FinTech & Digital Payments
-- Infrastructure), simulated demo data. SLA numbers here are the source of
-- truth and are mirrored verbatim in docs/sla-escalation-policy.md.
-- ---------------------------------------------------------------------------

INSERT INTO services (name, tier, owner, region, status) VALUES
    ('payment-gateway-api',     'tier-1', 'Payments Core Team',    'ap-south-1',   'healthy'),
    ('ledger-settlement-engine','tier-1', 'Core Banking Squad',    'ap-south-1',   'degraded'),
    ('kyc-verification-service','tier-2', 'Identity & Compliance', 'ap-south-1',   'healthy'),
    ('notification-dispatcher', 'tier-2', 'Platform Growth',       'ap-south-1',   'maintenance'),
    ('fraud-scoring-worker',    'tier-1', 'Risk Intelligence',     'us-east-1',    'healthy')
ON CONFLICT (name) DO NOTHING;

INSERT INTO sla_targets (service_id, tier, availability_target, response_minutes, resolution_minutes)
SELECT s.id, v.tier, v.availability_target, v.response_minutes, v.resolution_minutes
FROM (VALUES
    ('payment-gateway-api',     'tier-1', 99.99, 5,   60),
    ('ledger-settlement-engine','tier-1', 99.95, 15,  240),
    ('kyc-verification-service','tier-2', 99.90, 60,  480),
    ('notification-dispatcher', 'tier-2', 99.50, 120, 720),
    ('fraud-scoring-worker',    'tier-1', 99.95, 10,  120)
) AS v (service_name, tier, availability_target, response_minutes, resolution_minutes)
JOIN services s ON s.name = v.service_name
ON CONFLICT (service_id) DO NOTHING;

INSERT INTO incidents (service_id, severity, title, status, started_at, resolved_at, summary)
SELECT s.id, v.severity, v.title, v.status, v.started_at, v.resolved_at, v.summary
FROM (VALUES
    ('ledger-settlement-engine', 'SEV-1', 'Batch settlement lag exceeding 15m',
     'identified', TIMESTAMPTZ '2027-01-01T11:30:00Z', NULL,
     'High lock contention on primary ledger DB partition causing delayed merchant payouts.'),
    ('payment-gateway-api', 'SEV-2', 'Elevated 504 timeouts on UPI intent flow',
     'resolved', TIMESTAMPTZ '2026-12-30T08:15:00Z', TIMESTAMPTZ '2026-12-30T09:42:00Z',
     'Upstream bank switch latency spiked; mitigated by dynamic circuit-breaker routing.'),
    ('fraud-scoring-worker', 'SEV-2', 'Redis feature-store cache eviction storm',
     'monitoring', TIMESTAMPTZ '2027-01-01T06:00:00Z', NULL,
     'Memory threshold breach triggered LRU evictions; fallback to read-replica active while monitoring.'),
    ('kyc-verification-service', 'SEV-3', 'OCR document parser slow cold starts',
     'resolved', TIMESTAMPTZ '2026-12-28T14:20:00Z', TIMESTAMPTZ '2026-12-28T16:05:00Z',
     'Container image pull throttling delayed autoscaling during afternoon onboarding peak.'),
    ('notification-dispatcher', 'SEV-3', 'Webhook retry queue backlog',
     'resolved', TIMESTAMPTZ '2026-12-27T19:00:00Z', TIMESTAMPTZ '2026-12-27T20:30:00Z',
     'Down-tier merchant endpoint outage caused worker thread saturation; isolated dead-letter queue.')
) AS v (service_name, severity, title, status, started_at, resolved_at, summary)
JOIN services s ON s.name = v.service_name
WHERE NOT EXISTS (SELECT 1 FROM incidents i WHERE i.title = v.title);

INSERT INTO deployments (service_id, version, status, deployed_at, deployed_by, notes)
SELECT s.id, v.version, v.status, v.deployed_at, v.deployed_by, v.notes
FROM (VALUES
    ('ledger-settlement-engine', 'v4.18.2', 'rolled_back', TIMESTAMPTZ '2027-01-01T11:10:00Z',
     'arjun.mehta@novapay.io', 'Rolled back index migration patch after DB lock contention spiked.'),
    ('payment-gateway-api', 'v7.4.0', 'success', TIMESTAMPTZ '2026-12-31T22:00:00Z',
     'ci-release-bot', 'Added adaptive timeout headers for partner bank gateways.'),
    ('fraud-scoring-worker', 'v2.11.5', 'in_progress', TIMESTAMPTZ '2027-01-01T14:15:00Z',
     'priya.nair@novapay.io', 'Canary rollout (25% traffic) with increased Redis connection pool limits.'),
    ('kyc-verification-service', 'v3.9.1', 'success', TIMESTAMPTZ '2026-12-29T10:30:00Z',
     'rohan.kulkarni@novapay.io', 'Pre-warmed OCR worker pods to eliminate cold start latency.'),
    ('notification-dispatcher', 'v1.22.0', 'failed', TIMESTAMPTZ '2027-01-01T13:45:00Z',
     'devops-pipeline', 'Health check failed on staging-to-prod promotion due to missing Kafka topic ACL.')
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
