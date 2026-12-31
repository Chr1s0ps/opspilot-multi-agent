"""OpsPilot FastAPI entry point. Implements CONTRACT.md exactly."""

import logging
import os
import time
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .agents import run_pipeline
from .rag import index_documents
from .schemas import ChatRequest, ChatResponse, Citation, HealthResponse

load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("opspilot.main")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Index docs/ into pgvector at startup. Best-effort: /health and the SQL
    # route must still work if the database is briefly unavailable.
    try:
        index_documents()
    except Exception as exc:
        logger.warning("Startup document indexing skipped: %s", exc)
    yield


app = FastAPI(title="OpsPilot Backend", version="1.0.0", lifespan=lifespan)

_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins or ["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", service="opspilot-backend")


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    started = time.perf_counter()
    result = run_pipeline(request.query, request.session_id)
    latency_ms = int(round((time.perf_counter() - started) * 1000))
    return ChatResponse(
        answer=result.get("answer") or "No answer could be produced.",
        route=result.get("route", "sql"),  # type: ignore[arg-type]
        sql_used=result.get("sql_used"),
        citations=[Citation(**c) for c in result.get("citations") or []],
        latency_ms=latency_ms,
    )
