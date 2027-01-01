# OpsPilot — Multi-Agent Operations Assistant

<p align="center">
  <img src="frontend/assets/logo-gradient.png" alt="OpsPilot logo" width="120" />
</p>

<p align="center">
  <strong>Live demo:</strong> <a href="https://opspilot-blue.vercel.app/">opspilot-blue.vercel.app</a>
  · <strong>Backend health:</strong> <a href="https://opspilot-backend-7sc2.onrender.com/health">Render /health</a>
  · <strong>Built by Chris and Priyal</strong>
</p>

<p align="center">
  FastAPI · LangGraph · PostgreSQL + pgvector · Gemini · Supabase · Render · Vercel · Docker
</p>

> Free-tier note: the Render backend may take up to about a minute to wake
> after inactivity. Open the live demo once before recording or presenting.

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
git clone https://github.com/ChrisAndPriyal/opspilot-multi-agent.git
cd opspilot-multi-agent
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

## Live deployment

OpsPilot is deployed on free tiers while keeping the local Docker setup
intact:

- **Frontend:** Vercel static deployment from `frontend/` —
  <https://opspilot-blue.vercel.app/>
- **Backend:** Render Python web service from `backend/`, running
  `uvicorn app.main:app --host 0.0.0.0 --port $PORT` —
  <https://opspilot-backend-7sc2.onrender.com/health>
- **Database:** Supabase PostgreSQL with `pgvector`, seeded from
  `data/init.sql`; policy documents in `docs/` are indexed into the
  `documents` table at backend startup.
- **LLM:** Google AI Studio Gemini through the OpenAI-compatible endpoint
  (`gemini-2.5-flash`), configured only through private environment
  variables.
- **Frontend API routing:** localhost uses `http://localhost:8000` for Docker
  development; the deployed Vercel site uses the Render backend.
- **CORS:** Render allows the Vercel production origin and localhost.

Production changes flow through feature branches and pull requests reviewed
by Priyal-631 before merging into `main`. Vercel and Render redeploy from
`main` after merge.

## Team

Built by **Chris and Priyal**.

- Chris — [@Chr1s0ps](https://github.com/Chr1s0ps)
- Priyal — [@Priyal-631](https://github.com/Priyal-631)

## Security notes

- Secrets live only in `.env` (gitignored). `.env.example` contains
  placeholders, never real keys.
- The SQL agent connects as `opspilot_ro` (SELECT-only on `services`,
  `incidents`, `sla_targets`, `deployments`; no access to `documents`, no
  writes, no DDL), inside a read-only transaction with a 5-second statement
  timeout, and only after `validate_sql()` approves the statement.
- Work happens on feature branches; `main` is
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
