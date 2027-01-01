"""RAG agent support: chunk docs/, embed, index into pgvector, and search.

Embeddings are optional-external: if EMBEDDING_MODEL plus a key are set, an
OpenAI-compatible embeddings endpoint is used (it must return 1536-dimension
vectors to match documents.embedding). Otherwise a deterministic local
hashing embedding is used, so the demo works with zero API keys and zero
network calls. The same function embeds documents and queries, which keeps
the two sides consistent.
"""

import hashlib
import logging
import math
import os
import re
from pathlib import Path
from typing import Any

from .db import get_app_connection

logger = logging.getLogger("opspilot.rag")

EMBEDDING_DIM = 1536
_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9\-]*")


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def local_embedding(text: str) -> list[float]:
    """Deterministic signed hashing embedding (bag of words, L2-normalised)."""
    vector = [0.0] * EMBEDDING_DIM
    for token in _tokens(text):
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:4], "big") % EMBEDDING_DIM
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vector[index] += sign
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]


def embed_text(text: str) -> list[float]:
    model = os.getenv("EMBEDDING_MODEL", "").strip()
    api_key = (
        os.getenv("EMBEDDING_API_KEY", "").strip()
        or os.getenv("LLM_API_KEY", "").strip()
    )
    if model and api_key:
        try:
            from openai import OpenAI

            client = OpenAI(
                api_key=api_key,
                base_url=os.getenv(
                    "EMBEDDING_BASE_URL",
                    os.getenv("LLM_BASE_URL", "https://api.openai.com/v1"),
                ),
                timeout=15,
            )
            result = client.embeddings.create(model=model, input=text[:8000])
            vector = list(result.data[0].embedding)
            if len(vector) == EMBEDDING_DIM:
                return vector
            logger.warning(
                "Embedding model returned %d dims, expected %d; using local fallback",
                len(vector),
                EMBEDDING_DIM,
            )
        except Exception as exc:  # never let embeddings take the API down
            logger.warning("External embedding failed (%s); using local fallback", exc)
    return local_embedding(text)


def _vector_literal(vector: list[float]) -> str:
    return "[" + ",".join(f"{v:.6f}" for v in vector) + "]"


def chunk_markdown(text: str) -> list[tuple[int, str]]:
    """Split on ## headings; the 1-based section number is the citation page."""
    sections = re.split(r"(?m)^(?=## )", text)
    chunks: list[tuple[int, str]] = []
    for page, section in enumerate(sections, start=1):
        section = section.strip()
        if not section:
            continue
        # Keep chunks small enough for a readable citation snippet.
        paragraphs = [p.strip() for p in section.split("\n\n") if p.strip()]
        buffer = ""
        for paragraph in paragraphs:
            if buffer and len(buffer) + len(paragraph) > 900:
                chunks.append((page, buffer))
                buffer = paragraph
            else:
                buffer = f"{buffer}\n\n{paragraph}" if buffer else paragraph
        if buffer:
            chunks.append((page, buffer))
    return chunks


def index_documents(docs_dir: str | Path | None = None) -> int:
    """(Re)index every docs/*.md file. Returns the number of chunks stored."""
    directory = Path(docs_dir or os.getenv("DOCS_DIR", "/app/docs"))
    if not directory.is_dir():
        # Local (non-Docker) fallback: ../../docs relative to backend/app.
        fallback = Path(__file__).resolve().parents[2] / "docs"
        directory = fallback if fallback.is_dir() else directory
    if not directory.is_dir():
        logger.warning("Docs directory %s not found; RAG index skipped", directory)
        return 0

    stored = 0
    with get_app_connection() as conn:
        with conn.cursor() as cur:
            for path in sorted(directory.glob("*.md")):
                chunks = chunk_markdown(path.read_text(encoding="utf-8"))
                for chunk_index, (page, content) in enumerate(chunks):
                    cur.execute(
                        """
                        INSERT INTO documents (source, page, chunk_index, content, embedding)
                        VALUES (%s, %s, %s, %s, %s::vector)
                        ON CONFLICT (source, chunk_index) DO UPDATE
                        SET page = EXCLUDED.page,
                            content = EXCLUDED.content,
                            embedding = EXCLUDED.embedding
                        """,
                        (
                            path.name,
                            page,
                            chunk_index,
                            content,
                            _vector_literal(embed_text(content)),
                        ),
                    )
                    stored += 1
    logger.info("Indexed %d document chunks from %s", stored, directory)
    return stored


def _snippet(content: str, limit: int = 280) -> str:
    flat = re.sub(r"\s+", " ", content).strip()
    flat = flat.replace("**", "").replace("#", "").strip()
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"


def search_documents(query: str, limit: int = 3) -> list[dict[str, Any]]:
    """Vector search with a light keyword-overlap rerank for the local fallback."""
    query_vector = _vector_literal(embed_text(query))
    with get_app_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT source, page, content,
                       1 - (embedding <=> %s::vector) AS similarity
                FROM documents
                ORDER BY embedding <=> %s::vector
                LIMIT 12
                """,
                (query_vector, query_vector),
            )
            rows = cur.fetchall()

    query_tokens = set(_tokens(query))
    scored = []
    for source, page, content, similarity in rows:
        overlap = len(query_tokens & set(_tokens(content)))
        scored.append(
            (float(similarity or 0.0) + 0.05 * overlap, source, page, content)
        )
    scored.sort(key=lambda item: item[0], reverse=True)

    citations: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for _score, source, page, content in scored:
        if (source, page) in seen:
            continue
        seen.add((source, page))
        citations.append(
            {"source": source, "page": int(page), "snippet": _snippet(content)}
        )
        if len(citations) >= limit:
            break
    return citations
