from typing import Literal, Optional
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1)
    session_id: str = Field(default="default-session")


class Citation(BaseModel):
    source: str
    page: int = 1
    snippet: str


class ChatResponse(BaseModel):
    answer: str
    route: Literal["sql", "rag", "both"]
    sql_used: Optional[str] = None
    citations: list[Citation] = Field(default_factory=list)
    latency_ms: int
