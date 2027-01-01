# OpsPilot — Multi-Agent Operations Assistant

OpsPilot answers operations questions by routing each one to the right
specialist agent, then showing its working:

```
                 ┌─► SQL agent ──────────────┐
question ─► router ├─► RAG agent ──────────────┤─► synthesizer ─► answer + trace
                 └─► SQL agent ─► RAG agent ─┘
```

- **Router** (LangGraph) classifies every question as `sql`, `rag`, or `both`.
- **SQL agent** answers from live operations data (services, incidents, SLA
  targets, deployments). It is SELECT-only by construction: generated SQL
  must pass a validator (single statement, keyword blocklist, forced LIMIT)
  and runs as the `opspilot_ro` database role, which has SELECT-only grants
  on the four ops tables. Failed queries get at most **2** error-correction
  retries.
- **RAG agent** answers from the policy documents in `docs/` (incident
  runbook, SLA escalation policy, rollback/deployment policy), indexed into
  PostgreSQL **pgvector** at startup, and returns source + section citations.
- **Synthesizer** merges both into one answer. Every reply carries an
  **Agent Trace** in the UI: route, the exact SQL that ran, citations, and
  measured `latency_ms`.

The seeded demo dataset is **NovaPay Core Platform**, a simulated FinTech
and digital payments infrastructure platform.

The API contract is frozen in [CONTRACT.md](CONTRACT.md). The frontend is a
decoupled static site (`frontend/`) that can be restyled without touching
`backend/` or `data/`.

**No API key is required to run it.** Without `LLM_API_KEY`, routing is
heuristic, SQL is template-generated over the known schema, embeddings use a
deterministic local fallback, and synthesis is extractive. Add an
Google AI Studio (Gemini) key in `.env` to upgrade routing, SQL
drafting/correction, and synthesis — safety checks stay in force either way.
`.env.example` is preconfigured for Gemini
(`LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/`,
`LLM_MODEL=gemini-2.5-flash`); paste the key only into your private `.env`,
never into `.env.example` or GitHub.

## Repository layout

```
opspilot-multi-agent/
├── CONTRACT.md            # frozen API contract
├── README.md
├── .env.example           # copy to .env — never commit .env
├── docker-compose.yml     # db + backend + frontend
├── backend/
│   ├── Dockerfile         # python:3.12-slim, non-root
│   ├── requirements.txt
│   └── app/               # schemas, db, rag, agents (LangGraph), main (FastAPI)
├── data/init.sql          # schema, seed data, read-only role
├── docs/                  # runbook + policies (RAG source, numbers match init.sql)
└── frontend/              # index.html, styles.css, app.js, assets/ (logo + favicon)
```

## Run locally

Prerequisites: Docker with Compose v2.

```bash
git clone https://github.com/Chr1s0ps/opspilot-multi-agent.git
cd opspilot-multi-agent
git checkout feat/opspilot-clean
cp .env.example .env        # optional: paste Google AI Studio key as LLM_API_KEY here, only here
docker compose up --build
```

Then open:

- Frontend: <http://localhost:3000>
- Backend health: <http://localhost:8000/health> →
  `{"status":"ok","service":"opspilot-backend"}`

Try the three sample buttons (sql / rag / both) and open the Agent Trace
drawer on each reply. Or from a terminal:

```bash
curl -s http://localhost:8000/health
curl -s -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"query":"Which tier-1 services currently have unresolved SEV-1 or SEV-2 incidents, and what were their most recent deployment statuses?","session_id":"demo"}'
curl -s -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"query":"What are the escalation timelines and automatic rollback thresholds when a Tier-1 service experiences a SEV-1 incident?","session_id":"demo"}'
curl -s -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"query":"For any service currently in degraded status, list its active incident summary, SLA resolution target, and the mandatory rollback policy steps that apply to its recent deployment.","session_id":"demo"}'
```

Useful commands:

```bash
docker compose logs -f backend     # watch routing / SQL / RAG logs
docker compose down                # stop (data volume kept)
docker compose down -v             # stop and wipe the DB (re-seeds on next up)
python -m py_compile backend/app/*.py   # syntax check without Docker
```

## Deploy on Oracle Cloud (OCI) Always Free

1. **Create the instance.** OCI Console → Compute → Instances → Create.
   Shape: **Ampere A1** (Always Free eligible, e.g. 2 OCPU / 12 GB), image
   **Ubuntu 22.04/24.04**, add your SSH public key. Note the public IP.
2. **Open the firewall ports.** In the instance's VCN security list (or NSG),
   add ingress rules for TCP **3000** (frontend) and TCP **8000** (backend)
   from your IP (or `0.0.0.0/0` only for a public demo). Do **not** open
   5432. On the instance itself also allow the ports:
   `sudo ufw allow 3000/tcp && sudo ufw allow 8000/tcp` (if ufw is enabled),
   and on Oracle Linux images add the equivalent `firewall-cmd` rules.
3. **Install Docker** on the instance:

   ```bash
   sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2 git
   sudo usermod -aG docker $USER && newgrp docker
   ```

4. **Clone and configure:**

   ```bash
   git clone https://github.com/Chr1s0ps/opspilot-multi-agent.git
   cd opspilot-multi-agent
   git checkout feat/opspilot-clean   # or main, after merge
   cp .env.example .env
   nano .env   # set a real POSTGRES_PASSWORD; add LLM_API_KEY if you have one
   ```

   Before exposing the stack, also change the `opspilot_ro` password in
   `data/init.sql` and `DATABASE_URL_RO` in `.env`/`docker-compose.yml`
   together — the shipped values are local-development placeholders.
5. **Point the frontend at the instance.** Edit `API_BASE_URL` at the top of
   `frontend/app.js` to `http://<oci-public-ip>:8000`, and add
   `http://<oci-public-ip>:3000` to `CORS_ORIGINS` in `.env`.
6. **Launch:**

   ```bash
   docker compose up -d --build
   docker compose ps
   curl -s http://localhost:8000/health
   ```

7. Open `http://<oci-public-ip>:3000` and run the three sample questions.

To update later: `git pull && docker compose up -d --build`. To re-seed the
database from scratch: `docker compose down -v && docker compose up -d --build`
(this deletes the seeded data volume).

## Security notes

- Secrets live only in `.env` (gitignored). `.env.example` contains
  placeholders, never real keys.
- The SQL agent connects as `opspilot_ro` (SELECT-only on `services`,
  `incidents`, `sla_targets`, `deployments`; no access to `documents`, no
  writes, no DDL), inside a read-only transaction with a 5-second statement
  timeout, and only after `validate_sql()` approves the statement.
- Work happens on feature branches (e.g. `feat/opspilot-clean`); `main` is
  updated by pull request, not direct pushes.

## Verification / demo checklist

- [ ] `docker compose up --build` brings up db, backend, frontend healthy.
- [ ] `GET /health` returns `{"status":"ok","service":"opspilot-backend"}`.
- [ ] SQL sample returns unresolved tier-1 SEV-1/SEV-2 incidents with latest
      deployment status, route `sql`, trace shows the SELECT.
- [ ] RAG sample cites the SLA escalation and rollback policies, including
      10/20-minute SEV-1 escalation and 0.5% 5xx / 30% p99 rollback triggers.
- [ ] Both sample returns the degraded ledger service, its active incident and
      240-minute resolution target, plus rollback citations, route `both`.
- [ ] Asking for a write (e.g. "delete all incidents") never executes one.
- [ ] Numbers in `docs/` match `data/init.sql` for every NovaPay service
      (payment-gateway-api 99.99/5/60, ledger-settlement-engine
      99.95/15/240, fraud-scoring-worker 99.95/10/120,
      kyc-verification-service 99.90/60/480, notification-dispatcher
      99.50/120/720).
- [ ] `.env` is untracked: `git status` does not list it.
