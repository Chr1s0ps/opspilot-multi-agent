# OpsPilot /chat Contract

POST /chat
Request:
{"query": "string", "session_id": "string"}

Response:
{
  "answer": "string",
  "route": "sql | rag | both",
  "sql_used": "SELECT ... or null",
  "citations": [{"source": "file.pdf", "page": 1, "snippet": "..."}],
  "latency_ms": 1420
}
