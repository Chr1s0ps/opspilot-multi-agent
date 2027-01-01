"""Pydantic schemas mirroring CONTRACT.md exactly. Do not rename fields."""

from typing import Literal, Optional

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    session_id: str = Field(default="default", max_length=200)


class Citation(BaseModel):
    source: str
    page: int
    snippet: str


class ChatResponse(BaseModel):
    answer: str
    route: Literal["sql", "rag", "both"]
    sql_used: Optional[str] = None
    citations: list[Citation] = Field(default_factory=list)
    latency_ms: int


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: Literal["opspilot-backend"] = "opspilot-backend"
