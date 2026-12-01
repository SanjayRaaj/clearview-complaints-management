"""PostgreSQL adapters behind the tool interfaces (DS-02). Parameterised SQL only; no PII in errors.

Two connections, two roles (T-1.6 / INV-10):
  * ``app``   (role ``app_rw``)      - complaints, runs, handoffs, call log, letters, decisions.
                                       No ledger INSERT.
  * ``audit`` (role ``audit_writer``) - the only role that can append to ``audit_ledger``.
Neither role can read ``ground_truth`` or ``evaluation_*``.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Final

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from backend.app.tools import EVIDENCE_SOURCES, LetterStorageError

# source name -> (table, event column used for ordering)
_SOURCE_TABLES: Final[dict[str, tuple[str, str]]] = {
    "t24_transactions": ("src_t24", "txn_at"),
    "cams_card_disputes": ("src_cams", "opened_at"),
    "crm_case_history": ("src_crm", "contact_at"),
    "call_transcripts": ("src_verint", "call_at"),
}
# Fixed SQL per source: identifiers come from this table, never from input.
_SOURCE_SQL: Final[dict[str, str]] = {
    "t24_transactions": (
        "SELECT record_ref, incident_ref, event_date FROM src_t24 "
        "WHERE complaint_id = %s AND txn_at >= %s AND txn_at <= %s ORDER BY txn_at, record_ref"
    ),
    "cams_card_disputes": (
        "SELECT record_ref, incident_ref, event_date FROM src_cams "
        "WHERE complaint_id = %s ORDER BY opened_at, record_ref"
    ),
    "crm_case_history": (
        "SELECT record_ref, incident_ref, event_date FROM src_crm "
        "WHERE complaint_id = %s ORDER BY contact_at, record_ref"
    ),
    "call_transcripts": (
        "SELECT record_ref, incident_ref, event_date FROM src_verint "
        "WHERE complaint_id = %s ORDER BY call_at, record_ref"
    ),
}
if not (set(_SOURCE_SQL) == set(EVIDENCE_SOURCES) == set(_SOURCE_TABLES)):
    raise RuntimeError("evidence source tables out of sync")


def one(row: Any) -> Any:
    """Return a fetched row, or fail if the statement unexpectedly returned nothing."""
    if row is None:
        raise RuntimeError("statement returned no row")
    return row


@dataclass(frozen=True)
class Dsn:
    app: str  # login as app_rw
    audit: str  # login as audit_writer


def connect(dsn: str) -> psycopg.Connection[dict[str, Any]]:
    """Autocommit connection with dict rows and a statement timeout (no infinite waits)."""
    conn: psycopg.Connection[dict[str, Any]] = psycopg.connect(
        dsn, autocommit=True, row_factory=dict_row, connect_timeout=10, options="-c statement_timeout=15000"
    )
    return conn


@contextmanager
def tx(conn: psycopg.Connection[dict[str, Any]]) -> Iterator[None]:
    with conn.transaction():
        yield


class PgAudit:
    """AuditSink backed by ``audit_ledger`` through the ``audit_writer`` role."""

    def __init__(self, conn: psycopg.Connection[dict[str, Any]]) -> None:
        self._conn = conn

    def append(
        self,
        *,
        correlation_id: str,
        complaint_id: str | None,
        actor: str,
        event_type: str,
        refs: dict[str, Any],
        note: str | None,
    ) -> str:
        row = self._conn.execute(
            "INSERT INTO audit_ledger (correlation_id, complaint_id, actor, event_type, refs, note) "
            "VALUES (%s, %s, %s, %s, %s, %s) RETURNING seq",
            (correlation_id, complaint_id, actor, event_type, Jsonb(refs), note),
        ).fetchone()
        return f"AUD-{int(one(row)['seq']):06d}"


class PgCallLog:
    def __init__(self, conn: psycopg.Connection[dict[str, Any]]) -> None:
        self._conn = conn

    def record(
        self,
        *,
        call_ref: str,
        run_id: str | None,
        caller: str,
        tool: str,
        status: str,
        latency_ms: int,
        error_code: str | None,
    ) -> None:
        self._conn.execute(
            "INSERT INTO mcp_call_log (call_ref, run_id, caller, tool, status, latency_ms, error_code) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (call_ref, run_id, caller, tool, status, latency_ms, error_code),
        )


class PgEvidence:
    """EvidenceStore over the four mock source tables. Returns references and dates, never content (DR-21)."""

    def __init__(self, conn: psycopg.Connection[dict[str, Any]]) -> None:
        self._conn = conn

    def fetch(
        self, complaint_id: str, source: str, window_days: int | None, anchor: datetime | None
    ) -> list[dict[str, Any]] | None:
        sql = _SOURCE_SQL.get(source)
        if sql is None:
            return None
        controls = self._conn.execute(
            "SELECT demo_controls FROM complaints WHERE complaint_id = %s", (complaint_id,)
        ).fetchone()
        if controls is None:
            return None  # F-5: identifier cannot be resolved
        if source in (controls["demo_controls"] or {}).get("unavailable_sources", []):
            return None  # mock outage (DR-24 style), decided on the tool side
        if source == "t24_transactions":
            if anchor is None or window_days is None:
                return None
            params: tuple[Any, ...] = (complaint_id, anchor - timedelta(days=window_days), anchor)  # DR-12
        else:
            params = (complaint_id,)
        rows = self._conn.execute(sql, params).fetchall()
        return [
            {
                "record_ref": r["record_ref"],
                "incident_ref": r["incident_ref"],
                "event_date": r["event_date"].isoformat() if r["event_date"] else None,
            }
            for r in rows
        ]


class PgLetters:
    """LetterStore: body goes to ``letter_versions``; only ``LTR-<uuid>`` is returned (DR-20)."""

    def __init__(self, conn: psycopg.Connection[dict[str, Any]], run_id: str | None = None) -> None:
        self._conn = conn
        self._run_id = run_id

    def store(self, *, complaint_id: str, run_id: str | None, body: str) -> str:
        draft_ref = f"LTR-{uuid.uuid4()}"
        try:
            with tx(self._conn):
                row = one(
                    self._conn.execute(
                        "INSERT INTO letters (draft_ref, complaint_id, run_id) "
                        "VALUES (%s, %s, %s) RETURNING letter_id",
                        (draft_ref, complaint_id, run_id or self._run_id),
                    ).fetchone()
                )
                self._conn.execute(
                    "INSERT INTO letter_versions (letter_id, version_no, body, author_role) "
                    "VALUES (%s, 1, %s, 'draft-agent')",
                    (row["letter_id"], body),
                )
        except psycopg.Error as exc:
            raise LetterStorageError from exc
        return draft_ref


def category_for(conn: psycopg.Connection[dict[str, Any]]) -> Any:
    """DR-25: category resolved server-side from the stored Triage handoff of the same correlation_id."""

    def lookup(correlation_id: str) -> str | None:
        try:
            row = conn.execute(
                "SELECT h.payload #>> '{payload,intent,category}' AS category "
                "FROM handoffs h JOIN agent_runs a ON a.agent_run_id = h.agent_run_id "
                "JOIN pipeline_runs p ON p.run_id = a.run_id "
                "WHERE p.correlation_id = %s AND h.schema_name = 'triage' AND h.valid "
                "ORDER BY h.validated_at DESC LIMIT 1",
                (correlation_id,),
            ).fetchone()
        except (psycopg.Error, ValueError):
            return None
        return None if row is None else row["category"]

    return lookup


def demo_controls(conn: psycopg.Connection[dict[str, Any]], complaint_id: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT demo_controls FROM complaints WHERE complaint_id = %s", (complaint_id,)
    ).fetchone()
    return dict(row["demo_controls"]) if row else {}
