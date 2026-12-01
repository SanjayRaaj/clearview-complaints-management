"""MOCK ``notification-service`` (DS-02). Sends nothing; records the call and returns a reference.

Only the Review Service may call it, and only with a reference to a recorded ``approve_dispatch`` human
decision (INV-01, INV-07). Agents hold no path to it: ``AGENT_TOOLS`` excludes it and ``ToolBelt``
enforces that.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any, Final

import psycopg

from backend.app.db import PgCallLog
from backend.app.tools import FaultPlan, ToolError, ToolNotPermittedError, new_call_ref

CALLER: Final[str] = "review-service"
Conn = psycopg.Connection[dict[str, Any]]


class NotificationService:
    def __init__(self, conn: Conn, faults: FaultPlan | None = None) -> None:
        self._conn = conn
        self._log = PgCallLog(conn)
        self._faults = faults or FaultPlan()

    def send(
        self, *, caller: str, run_id: str | None, complaint_id: str, attempt_no: int, decision_id: str
    ) -> str:
        if caller != CALLER:
            raise ToolNotPermittedError
        call_ref = new_call_ref("notification-service")
        started = datetime.now(UTC)
        try:
            decision = self._conn.execute(
                "SELECT 1 FROM review_decisions WHERE decision_id = %s AND complaint_id = %s "
                "AND pathway = 'approve_dispatch'",
                (decision_id, complaint_id),
            ).fetchone()
            if decision is None:
                raise ToolError("invalid_request")  # no human decision, no notification
            if self._faults.should_fail("notification-service", "send"):
                raise ToolError("notification_failed")
        except ToolError as exc:
            self._record(call_ref, run_id, started, "error", exc.code)
            raise
        self._record(call_ref, run_id, started, "ok", None)
        digest = hashlib.sha256(f"{complaint_id}|{attempt_no}|{decision_id}".encode()).hexdigest()[:12]
        return f"NS-{digest}"

    def _record(
        self, call_ref: str, run_id: str | None, started: datetime, status: str, code: str | None
    ) -> None:
        self._log.record(
            call_ref=call_ref,
            run_id=run_id,
            caller=CALLER,
            tool="notification-service",
            status=status,
            latency_ms=int((datetime.now(UTC) - started).total_seconds() * 1000),
            error_code=code,
        )
