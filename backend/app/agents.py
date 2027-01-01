"""OpsPilot multi-agent pipeline (LangGraph).

    router ──► sql_agent ──────────────┐
           ├─► rag_agent ──────────────┤
           └─► sql_agent ─► rag_agent ─┴─► synthesizer

Every agent works with no LLM key: routing is heuristic, SQL generation is
template-based over the known schema, and synthesis is extractive. When
LLM_API_KEY is configured, an OpenAI-compatible model is used for routing,
SQL drafting/correction, and synthesis, with the deterministic path as the
fallback on any error or invalid output. Safety never depends on the model:
generated SQL must pass validate_sql() and runs as the SELECT-only
opspilot_ro role (see db.py).
"""

import logging
import os
import re
from typing import Any, Optional, TypedDict

from langgraph.graph import END, StateGraph

from .db import run_select
from .rag import search_documents

logger = logging.getLogger("opspilot.agents")

MAX_SQL_RETRIES = 2  # initial attempt + at most 2 error-correction retries

SCHEMA_DESCRIPTION = """
Tables (read-only):
- services(id, name, tier ['tier-1'|'tier-2'], owner, region, status ['healthy'|'degraded'|'down'|'maintenance'], created_at)
- incidents(id, service_id -> services.id, severity ['SEV-1'|'SEV-2'|'SEV-3'], title, status ['investigating'|'identified'|'monitoring'|'resolved'], started_at, resolved_at, summary)
- sla_targets(id, service_id -> services.id, tier, availability_target, response_minutes, resolution_minutes)
- deployments(id, service_id -> services.id, version, status ['success'|'failed'|'rolled_back'|'in_progress'], deployed_at, deployed_by, notes)
Known services: payment-gateway-api, ledger-settlement-engine,
fraud-scoring-worker (tier-1); kyc-verification-service,
notification-dispatcher (tier-2). NovaPay Core Platform simulated data.
""".strip()


class OpsState(TypedDict, total=False):
    query: str
    session_id: str
    route: str
    sql_used: Optional[str]
    sql_rows: list[dict[str, Any]]
    sql_error: Optional[str]
    citations: list[dict[str, Any]]
    answer: str


# ---------------------------------------------------------------------------
# Optional LLM (OpenAI-compatible). Returns None when unconfigured/failing.
# ---------------------------------------------------------------------------

def _llm_chat(system: str, user: str) -> Optional[str]:
    api_key = os.getenv("LLM_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        from openai import OpenAI

        client = OpenAI(
            api_key=api_key,
            base_url=os.getenv("LLM_BASE_URL", "https://api.openai.com/v1"),
            timeout=20,
        )
        response = client.chat.completions.create(
            model=os.getenv("LLM_MODEL", "gpt-4o-mini"),
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0,
        )
        return (response.choices[0].message.content or "").strip() or None
    except Exception as exc:
        logger.warning("LLM call failed (%s); using deterministic fallback", exc)
        return None


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------

_RAG_HINTS = (
    "policy", "runbook", "escalat", "rollback rule", "when should", "how do",
    "how should", "what does", "procedure", "postmortem", "error budget",
    "severity definition", "define", "explain the", "guideline",
)
_SQL_HINTS = (
    "how many", "list", "show", "count", "latest", "recent", "open incident",
    "which service", "status of", "deployed", "deployment", "rolled back",
    "sla target", "availability target", "degraded", "down", "owner of",
)


def _route_hints(query: str) -> tuple[bool, bool]:
    text = query.lower()
    return (
        any(hint in text for hint in _SQL_HINTS),
        any(hint in text for hint in _RAG_HINTS),
    )


def heuristic_route(query: str) -> str:
    wants_sql, wants_rag = _route_hints(query)
    # Questions naming live data plus a rule ("open SEV-2s and the escalation
    # policy") need both agents; pure "what is the SLA policy" stays RAG.
    if wants_rag and wants_sql:
        return "both"
    if wants_rag:
        return "rag"
    return "sql"


def router_node(state: OpsState) -> OpsState:
    query = state["query"]
    route = heuristic_route(query)
    wants_sql, wants_rag = _route_hints(query)
    # Clear live-data-only or document-only questions keep the deterministic
    # route. The LLM is only a tie-breaker when neither hint set matches;
    # otherwise it can turn a pure SQL sample into an unnecessary both route.
    if wants_sql or wants_rag:
        logger.info("Routed %r -> %s", query[:80], route)
        return {"route": route}
    llm_route = _llm_chat(
        "Classify an operations question. Reply with exactly one word: "
        "sql (needs live database rows), rag (needs policy/runbook documents), "
        "or both (needs rows and documents).",
        query,
    )
    if llm_route and llm_route.lower().strip(" .") in {"sql", "rag", "both"}:
        route = llm_route.lower().strip(" .")
    logger.info("Routed %r -> %s", query[:80], route)
    return {"route": route}


# ---------------------------------------------------------------------------
# SQL agent: validation, generation, capped error-correction loop
# ---------------------------------------------------------------------------

_BLOCKED_KEYWORDS = {
    "insert", "update", "delete", "drop", "alter", "truncate", "create",
    "grant", "revoke", "copy", "call", "do", "vacuum", "analyze", "reindex",
    "comment", "security", "into", "merge", "replace", "lock", "listen",
    "notify", "prepare", "execute", "deallocate", "checkpoint", "cluster",
}


def validate_sql(sql: str) -> str:
    """Enforce SELECT-only, single statement. Raises ValueError if unsafe."""
    if not sql or not sql.strip():
        raise ValueError("Empty SQL")
    cleaned = sql.strip().strip("`").strip()
    if cleaned.lower().startswith("sql\n"):
        cleaned = cleaned[4:].strip()
    if "--" in cleaned or "/*" in cleaned:
        raise ValueError("SQL comments are not allowed")
    cleaned = cleaned.rstrip(";").strip()
    if ";" in cleaned:
        raise ValueError("Only a single statement is allowed")
    lowered = cleaned.lower()
    if not (lowered.startswith("select") or lowered.startswith("with")):
        raise ValueError("Only SELECT queries are allowed")
    words = set(re.findall(r"[a-z_]+", lowered))
    blocked = words & _BLOCKED_KEYWORDS
    if blocked:
        raise ValueError(f"Blocked keyword(s): {', '.join(sorted(blocked))}")
    if "select" not in words:
        raise ValueError("Query must contain a SELECT")
    if not re.search(r"\blimit\s+\d+", lowered):
        cleaned = f"{cleaned} LIMIT 100"
    return cleaned


_SERVICES = (
    "payment-gateway-api", "ledger-settlement-engine",
    "kyc-verification-service", "notification-dispatcher",
    "fraud-scoring-worker",
)


def deterministic_sql(query: str) -> str:
    """Template SQL over the known schema — the no-LLM generation path."""
    text = query.lower()
    service = next((name for name in _SERVICES if name in text), None)
    severity = next(
        (sev for sev in ("sev-1", "sev-2", "sev-3") if sev in text), None
    )
    service_filter = f" AND s.name = '{service}'" if service else ""

    if (
        "degraded" in text
        and "incident" in text
        and ("sla" in text or "resolution target" in text)
    ):
        return (
            "SELECT s.name AS service, s.status AS service_status, "
            "i.severity, i.title, i.status AS incident_status, i.summary, "
            "t.availability_target, t.response_minutes, "
            "t.resolution_minutes, d.version AS latest_deployment_version, "
            "d.status AS latest_deployment_status, d.notes AS deployment_notes "
            "FROM services s "
            "JOIN incidents i ON i.service_id = s.id "
            "JOIN sla_targets t ON t.service_id = s.id "
            "LEFT JOIN LATERAL ("
            "SELECT version, status, notes FROM deployments "
            "WHERE service_id = s.id ORDER BY deployed_at DESC LIMIT 1"
            ") d ON true "
            "WHERE s.status = 'degraded' AND i.status <> 'resolved' "
            "ORDER BY i.started_at DESC LIMIT 20"
        )
    if (
        "incident" in text
        and "deployment" in text
        and ("unresolved" in text or "open" in text or "active" in text)
    ):
        tier_filter = ""
        if "tier-1" in text or "tier 1" in text:
            tier_filter = " AND s.tier = 'tier-1'"
        elif "tier-2" in text or "tier 2" in text:
            tier_filter = " AND s.tier = 'tier-2'"
        severity_filter = ""
        if "sev-1" in text and "sev-2" in text:
            severity_filter = " AND i.severity IN ('SEV-1', 'SEV-2')"
        elif severity:
            severity_filter = f" AND i.severity = '{severity.upper()}'"
        return (
            "SELECT s.name AS service, s.tier, s.status AS service_status, "
            "i.severity, i.title, i.status AS incident_status, i.started_at, "
            "i.summary, d.version AS latest_deployment_version, "
            "d.status AS latest_deployment_status, d.deployed_at, "
            "d.deployed_by, d.notes AS deployment_notes "
            "FROM incidents i "
            "JOIN services s ON s.id = i.service_id "
            "LEFT JOIN LATERAL ("
            "SELECT version, status, deployed_at, deployed_by, notes "
            "FROM deployments WHERE service_id = s.id "
            "ORDER BY deployed_at DESC LIMIT 1"
            ") d ON true "
            f"WHERE i.status <> 'resolved'{tier_filter}{severity_filter}"
            f"{service_filter} ORDER BY i.started_at DESC LIMIT 20"
        )
    if "rolled back" in text or "rollback" in text and "deployment" in text:
        return (
            "SELECT s.name AS service, d.version, d.status, d.deployed_at, "
            "d.deployed_by, d.notes FROM deployments d "
            "JOIN services s ON s.id = d.service_id "
            f"WHERE d.status = 'rolled_back'{service_filter} "
            "ORDER BY d.deployed_at DESC LIMIT 20"
        )
    if "deployment" in text or "deployed" in text or "version" in text:
        return (
            "SELECT s.name AS service, d.version, d.status, d.deployed_at, "
            "d.deployed_by, d.notes FROM deployments d "
            "JOIN services s ON s.id = d.service_id "
            f"WHERE 1 = 1{service_filter} "
            "ORDER BY d.deployed_at DESC LIMIT 20"
        )
    if "sla" in text or "availability" in text or "target" in text:
        return (
            "SELECT s.name AS service, t.tier, t.availability_target, "
            "t.response_minutes, t.resolution_minutes FROM sla_targets t "
            "JOIN services s ON s.id = t.service_id "
            f"WHERE 1 = 1{service_filter} ORDER BY t.tier, s.name LIMIT 20"
        )
    if "how many" in text and "incident" in text:
        return (
            "SELECT i.severity, i.status, COUNT(*) AS incident_count "
            "FROM incidents i JOIN services s ON s.id = i.service_id "
            f"WHERE 1 = 1{service_filter} "
            "GROUP BY i.severity, i.status ORDER BY i.severity, i.status LIMIT 20"
        )
    if "incident" in text:
        severity_filter = (
            f" AND i.severity = '{severity.upper()}'" if severity else ""
        )
        open_filter = (
            " AND i.status <> 'resolved'"
            if any(word in text for word in ("open", "active", "unresolved", "current"))
            else ""
        )
        return (
            "SELECT s.name AS service, i.severity, i.title, i.status, "
            "i.started_at, i.resolved_at, i.summary FROM incidents i "
            "JOIN services s ON s.id = i.service_id "
            f"WHERE 1 = 1{service_filter}{severity_filter}{open_filter} "
            "ORDER BY i.started_at DESC LIMIT 20"
        )
    if "degraded" in text or "down" in text or "unhealthy" in text:
        return (
            "SELECT name, tier, owner, region, status FROM services "
            "WHERE status <> 'healthy' ORDER BY tier, name LIMIT 20"
        )
    # Default: service inventory (also answers "which services are tier-1?").
    tier_filter = ""
    if "tier-1" in text or "tier 1" in text:
        tier_filter = " WHERE tier = 'tier-1'"
    elif "tier-2" in text or "tier 2" in text:
        tier_filter = " WHERE tier = 'tier-2'"
    return (
        "SELECT name, tier, owner, region, status FROM services"
        f"{tier_filter} ORDER BY tier, name LIMIT 20"
    )


def _llm_sql(query: str, error: Optional[str] = None, previous: Optional[str] = None) -> Optional[str]:
    if error and previous:
        prompt = (
            f"Question: {query}\nThis PostgreSQL SELECT failed:\n{previous}\n"
            f"Error: {error}\nReturn one corrected SELECT only, no explanation."
        )
    else:
        prompt = f"Question: {query}\nReturn one PostgreSQL SELECT only, no explanation."
    return _llm_chat(
        "You write read-only PostgreSQL SELECT queries. Never write, never use "
        f"comments, always end with a LIMIT.\n{SCHEMA_DESCRIPTION}",
        prompt,
    )


def _known_pattern_sql(query: str) -> Optional[str]:
    """Rich deterministic SQL for the demo's known incident patterns."""
    text = query.lower()
    degraded_pattern = (
        "degraded" in text
        and "incident" in text
        and ("sla" in text or "resolution target" in text)
    )
    unresolved_pattern = (
        "incident" in text
        and "deployment" in text
        and any(word in text for word in ("unresolved", "open", "active"))
    )
    if degraded_pattern or unresolved_pattern:
        return deterministic_sql(query)
    return None


def sql_node(state: OpsState) -> OpsState:
    query = state["query"]
    candidate = _known_pattern_sql(query) or _llm_sql(query) or deterministic_sql(query)
    last_error: Optional[str] = None

    for attempt in range(MAX_SQL_RETRIES + 1):
        try:
            sql = validate_sql(candidate)
            rows = run_select(sql)
            return {"sql_used": sql, "sql_rows": rows, "sql_error": None}
        except Exception as exc:
            last_error = str(exc)
            logger.warning("SQL attempt %d failed: %s", attempt + 1, last_error)
            if attempt == MAX_SQL_RETRIES:
                break
            # Error-correction: ask the LLM to fix it, else fall back to the
            # deterministic template (which also rescues bad LLM SQL).
            candidate = (
                _llm_sql(query, error=last_error, previous=candidate)
                or deterministic_sql(query)
            )

    return {"sql_used": None, "sql_rows": [], "sql_error": last_error}


# ---------------------------------------------------------------------------
# RAG agent
# ---------------------------------------------------------------------------

def rag_node(state: OpsState) -> OpsState:
    try:
        citations = search_documents(state["query"], limit=3)
        return {"citations": citations}
    except Exception as exc:
        logger.warning("RAG search failed: %s", exc)
        return {"citations": []}


# ---------------------------------------------------------------------------
# Synthesizer
# ---------------------------------------------------------------------------

def _format_rows(rows: list[dict[str, Any]], limit: int = 8) -> str:
    if not rows:
        return "No matching rows were found in the operations database."
    lines = []
    for row in rows[:limit]:
        parts = [
            f"{key}: {value}" for key, value in row.items() if value is not None
        ]
        lines.append("- " + ", ".join(parts))
    if len(rows) > limit:
        lines.append(f"- …and {len(rows) - limit} more row(s) in the trace.")
    return "\n".join(lines)


def synthesizer_node(state: OpsState) -> OpsState:
    route = state.get("route", "sql")
    rows = state.get("sql_rows") or []
    citations = state.get("citations") or []
    sql_error = state.get("sql_error")

    facts: list[str] = []
    if route in ("sql", "both"):
        if sql_error:
            facts.append(
                "I could not complete the database lookup "
                f"({sql_error}). Check that the db service is healthy."
            )
        else:
            facts.append("From the operations database:\n" + _format_rows(rows))
    if route in ("rag", "both"):
        if citations:
            doc_lines = [
                f"- {c['source']} (section {c['page']}): {c['snippet']}"
                for c in citations
            ]
            facts.append("From the policy documents:\n" + "\n".join(doc_lines))
        else:
            facts.append(
                "No matching policy document was found. Try asking about the "
                "incident runbook, SLA escalation, or rollback policy."
            )

    fallback_answer = "\n\n".join(facts)
    llm_answer = _llm_chat(
        "You are OpsPilot, an operations assistant. Answer using only the "
        "facts provided. Database rows are matching records for the question: "
        "if rows are present, never say there is no mention of the requested "
        "incidents/services. State each matching service with its severity, "
        "incident status/title and latest deployment status when present. "
        "Keep it concise, name services/severities exactly, and never invent "
        "numbers. Plain text, short bullet lists allowed.",
        f"Question: {state['query']}\n\nFacts:\n{fallback_answer}",
    )
    return {"answer": llm_answer or fallback_answer}


# ---------------------------------------------------------------------------
# Graph assembly
# ---------------------------------------------------------------------------

def _after_router(state: OpsState) -> str:
    return state.get("route", "sql")


def _after_sql(state: OpsState) -> str:
    return "rag" if state.get("route") == "both" else "synthesize"


def build_graph():
    graph = StateGraph(OpsState)
    graph.add_node("router", router_node)
    graph.add_node("sql_agent", sql_node)
    graph.add_node("rag_agent", rag_node)
    graph.add_node("synthesizer", synthesizer_node)

    graph.set_entry_point("router")
    graph.add_conditional_edges(
        "router",
        _after_router,
        {"sql": "sql_agent", "rag": "rag_agent", "both": "sql_agent"},
    )
    graph.add_conditional_edges(
        "sql_agent",
        _after_sql,
        {"rag": "rag_agent", "synthesize": "synthesizer"},
    )
    graph.add_edge("rag_agent", "synthesizer")
    graph.add_edge("synthesizer", END)
    return graph.compile()


_GRAPH = None


def run_pipeline(query: str, session_id: str) -> OpsState:
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_graph()
    result = _GRAPH.invoke(
        {
            "query": query,
            "session_id": session_id,
            "route": "sql",
            "sql_used": None,
            "sql_rows": [],
            "sql_error": None,
            "citations": [],
            "answer": "",
        }
    )
    return result  # type: ignore[return-value]
