# OpsPilot API Contract

This contract is frozen for the portfolio build. The frontend (`frontend/`) may be
restyled freely, but it must keep consuming exactly these endpoints and fields.
The backend (`backend/`) must not rename, remove, or retype any field below.

## GET /health

Response `200`:

```json
{ "status": "ok", "service": "opspilot-backend" }
```

## POST /chat

Request:

```json
{ "query": "string", "session_id": "string" }
```

Response `200`:

```json
{
  "answer": "string",
  "route": "sql | rag | both",
  "sql_used": "SELECT ... or null",
  "citations": [{ "source": "file.md", "page": 1, "snippet": "..." }],
  "latency_ms": 1420
}
```

### Field rules

- `route` is exactly one of `sql`, `rag`, or `both`.
- `sql_used` is the single read-only `SELECT` statement that actually ran, or
  `null` when the route did not touch the database.
- `citations` is an empty array when the route did not use the documents.
  Each citation names the source file in `docs/`, the 1-based section ("page")
  the chunk came from, and a short verbatim `snippet`.
- `latency_ms` is the measured end-to-end handler time in whole milliseconds.
- `session_id` is accepted and echoed nowhere; it exists so the UI can group a
  conversation and so a future memory layer has a stable key.
