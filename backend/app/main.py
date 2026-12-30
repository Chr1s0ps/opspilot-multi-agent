import time
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.schemas import ChatRequest, ChatResponse, Citation

app = FastAPI(title="OpsPilot API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "opspilot-backend"}


@app.post("/chat", response_model=ChatResponse)
def chat_endpoint(payload: ChatRequest) -> ChatResponse:
    start = time.perf_counter()

    answer = (
        f"[Stub] Received query: '{payload.query}'. "
        "LangGraph router, read-only SQL agent, and RAG agent will plug in at Phase 2."
    )

    elapsed_ms = int((time.perf_counter() - start) * 1000)
    return ChatResponse(
        answer=answer,
        route="both",
        sql_used="SELECT 1 AS stub_check;",
        citations=[
            Citation(
                source="policy-stub.pdf",
                page=1,
                snippet="Placeholder citation until RAG indexing is connected.",
            )
        ],
        latency_ms=elapsed_ms,
    )
