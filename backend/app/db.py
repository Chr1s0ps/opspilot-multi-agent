"""Database access.

Two connections exist on purpose:

- ``get_app_connection`` — the owner connection, used only by the RAG
  indexer/search over the ``documents`` table.
- ``get_readonly_connection`` — connects as ``opspilot_ro``, the role created
  in data/init.sql with SELECT-only grants on services, incidents,
  sla_targets and deployments. The SQL agent can only ever use this one, so
  even a hostile generated query cannot write or run DDL.
"""

import os
from contextlib import contextmanager
from typing import Any, Iterator

import psycopg2
import psycopg2.extras


def _dsn(env_name: str, default: str) -> str:
    return os.getenv(env_name, default)


@contextmanager
def get_app_connection() -> Iterator[Any]:
    conn = psycopg2.connect(
        _dsn(
            "DATABASE_URL",
            "postgresql://opspilot:change-me-local-dev-only@localhost:5432/opspilot",
        ),
        connect_timeout=5,
    )
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextmanager
def get_readonly_connection() -> Iterator[Any]:
    conn = psycopg2.connect(
        _dsn(
            "DATABASE_URL_RO",
            "postgresql://opspilot_ro:opspilot_ro_dev_only@localhost:5432/opspilot",
        ),
        connect_timeout=5,
    )
    try:
        # Belt and braces on top of the role's grants: force this session
        # read-only and cap any single statement at 5 seconds.
        with conn.cursor() as cur:
            cur.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
            cur.execute("SET statement_timeout = '5s'")
        yield conn
    finally:
        conn.rollback()
        conn.close()


def run_select(sql: str) -> list[dict[str, Any]]:
    """Execute one already-validated SELECT as opspilot_ro; return dict rows."""
    with get_readonly_connection() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql)
            return [dict(row) for row in cur.fetchall()]
