"""Review Service (T-2.8, T-4.7): the only code path that records human decisions and dispatches.

Rules enforced here, for every mutating call:
  1. the case row is locked and its state is checked against the state machine (409 on an illegal move);
  2. the audit record is appended BEFORE the state change is committed; if the audit write fails the
     app transaction rolls back and nothing changes (AC-11);
  3. nothing is dispatched without a recorded ``approve_dispatch`` decision by a reviewer role, every
     human-review reason acknowledged (DR-17), and a valid Draft handoff on the current run.
There is no other function that writes ``Dispatched``. Auto-dispatch is disabled (DS-01).

DEMO notes: a reviewer's free-text reason is stored in ``review_decisions.reason_ref`` (synthetic data
only); the audit ledger carries references, never the text. The ledger is written through a second
connection (role ``audit_writer``), so "audit before state change" is an ordering guarantee, not one
database transaction: a rolled-back state change can leave an audit record behind, never the reverse.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from typing import Any, Final

import psycopg

from agents.common import REASON_ORDER
from backend.app.auth import Principal
from backend.app.db import PgAudit, one, tx
from backend.app.notification import CALLER, NotificationService
from backend.app.orchestrator import Orchestrator, RunResult, demo_clock
from backend.app.sanitise import sanitise_text
from backend.app.tools import FaultPlan, ToolError

Conn = psycopg.Connection[dict[str, Any]]

HITL_THRESHOLD_GBP: Final[Decimal] = Decimal("150")  # BR-02, strictly greater than
MAX_LETTER_CHARS: Final[int] = 20_000
MAX_REASON_CHARS: Final[int] = 500
NIL_UUID: Final[str] = "00000000-0000-0000-0000-000000000000"
PATHWAYS: Final[tuple[str, ...]] = ("approve_dispatch", "request_retriage", "escalate_investigations")
PIPELINE_STATES: Final[tuple[str, ...]] = (
    "Received",
    "Triaged",
    "EvidenceCompiled",
    "PolicyDetermined",
    "Drafted",
)
ALL_STATES: Final[tuple[str, ...]] = (
    *PIPELINE_STATES,
    "PendingHumanReview",
    "ExceptionQueue",
    "Dispatched",
    "Investigations",
)
# spec.md section 8.1. ReadyToDispatch is not enabled (D-05). Dispatched and Investigations are terminal.
TRANSITIONS: Final[frozenset[tuple[str, str]]] = frozenset(
    {
        ("Received", "Triaged"),
        ("Triaged", "EvidenceCompiled"),
        ("EvidenceCompiled", "PolicyDetermined"),
        ("PolicyDetermined", "Drafted"),
        ("Drafted", "PendingHumanReview"),
        *((s, "ExceptionQueue") for s in PIPELINE_STATES),
        ("ExceptionQueue", "PendingHumanReview"),
        ("PendingHumanReview", "Dispatched"),
        ("PendingHumanReview", "Investigations"),
        ("PendingHumanReview", "Received"),  # request_retriage
    }
)


class ReviewError(Exception):
    """Mapped to a generic client message; the code is for tests and server logs only."""

    def __init__(self, status_code: int, message: str, code: str) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.message = message
        self.code = code


class AuditWriteError(Exception):
    """The audit ledger could not be appended; the caller must not change state (AC-11, TC-18)."""


class DispatchFailedError(Exception):
    """``notification-service`` failed; the case stays in PendingHumanReview."""


def conflict(code: str) -> ReviewError:
    return ReviewError(409, "Conflict", code)


def check_transition(current: str, target: str) -> None:
    if (current, target) not in TRANSITIONS:
        raise conflict("illegal_transition")


def _num(value: Any) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def order_reasons(reasons: set[str] | list[str]) -> list[str]:
    wanted = set(reasons)
    return [r for r in REASON_ORDER if r in wanted]


class ReviewService:
    def __init__(
        self,
        app: Conn,
        audit: Conn,
        *,
        faults: FaultPlan | None = None,
        clock: Callable[[], datetime] = demo_clock,
    ) -> None:
        self._app = app
        self._audit_conn = audit
        self._faults = faults or FaultPlan()
        self._clock = clock

    # -- audit -----------------------------------------------------------------------------------------
    def _audit(
        self, who: Principal, case: dict[str, Any], event_type: str, refs: dict[str, Any], note: str
    ) -> str:
        if self._faults.should_fail("audit-logger", "review"):
            raise AuditWriteError
        try:
            return PgAudit(self._audit_conn).append(
                correlation_id=str(case["correlation_id"]) if case.get("correlation_id") else NIL_UUID,
                complaint_id=case["complaint_id"],
                actor=f"{CALLER}:{who.role}:{who.subject}",
                event_type=event_type,
                refs=refs,
                note=note,
            )
        except Exception as exc:  # noqa: BLE001 - any ledger failure is reported generically
            raise AuditWriteError from exc

    # -- reads used by the gate ------------------------------------------------------------------------
    def _lock_case(self, complaint_id: str) -> dict[str, Any]:
        row = self._app.execute(
            "SELECT c.complaint_id, c.status, c.current_run_id, r.correlation_id, r.attempt_no "
            "FROM complaints c LEFT JOIN pipeline_runs r ON r.run_id = c.current_run_id "
            "WHERE c.complaint_id = %s FOR UPDATE OF c",
            (complaint_id,),
        ).fetchone()
        if row is None:
            raise ReviewError(404, "Not found", "case_not_found")
        return dict(row)

    def _draft(self, run_id: Any) -> dict[str, Any] | None:
        if run_id is None:
            return None
        row = self._app.execute(
            "SELECT h.payload FROM handoffs h JOIN agent_runs a ON a.agent_run_id = h.agent_run_id "
            "WHERE a.run_id = %s AND h.schema_name = 'draft' AND h.valid "
            "ORDER BY h.validated_at DESC LIMIT 1",
            (run_id,),
        ).fetchone()
        return None if row is None else dict(row["payload"])

    def _effective_amount(self, complaint_id: str, run_id: Any, draft: dict[str, Any]) -> Decimal:
        row = self._app.execute(
            "SELECT amount_after_gbp FROM redress_overrides WHERE complaint_id = %s AND run_id = %s "
            "ORDER BY created_at DESC, override_id DESC LIMIT 1",
            (complaint_id, run_id),
        ).fetchone()
        if row is not None:
            return _num(row["amount_after_gbp"])
        return _num(draft["payload"]["redress_package"]["amount_gbp"])

    @staticmethod
    def effective_reasons(draft: dict[str, Any], amount: Decimal) -> list[str]:
        reasons = set(draft["human_review_reasons"])
        if (
            amount > HITL_THRESHOLD_GBP
        ):  # BR-02: an override above the trigger adds the reason, never removes one
            reasons.add("redress_above_150")
        return order_reasons(reasons)

    def _acknowledged(self, run_id: Any) -> set[str]:
        rows = self._app.execute("SELECT reason FROM reason_acknowledgements WHERE run_id = %s", (run_id,))
        return {r["reason"] for r in rows.fetchall()}

    def _require_pending(self, case: dict[str, Any]) -> tuple[dict[str, Any], Decimal, list[str]]:
        if case["status"] != "PendingHumanReview":
            raise conflict("illegal_transition")
        draft = self._draft(case["current_run_id"])
        if draft is None:
            raise conflict("no_draft_handoff")  # a case without a valid Draft handoff can only be re-triaged
        amount = self._effective_amount(case["complaint_id"], case["current_run_id"], draft)
        return draft, amount, self.effective_reasons(draft, amount)

    # -- review view -----------------------------------------------------------------------------------
    def view(self, complaint_id: str) -> dict[str, Any]:
        c = self._app.execute(
            "SELECT c.complaint_id, c.status, c.current_run_id, r.attempt_no FROM complaints c "
            "LEFT JOIN pipeline_runs r ON r.run_id = c.current_run_id WHERE c.complaint_id = %s",
            (complaint_id,),
        ).fetchone()
        if c is None:
            raise ReviewError(404, "Not found", "case_not_found")
        run_id = c["current_run_id"]
        draft = self._draft(run_id)
        out: dict[str, Any] = {
            "complaint_id": complaint_id,
            "status": c["status"],
            "run_id": str(run_id) if run_id else None,
            "attempt_no": c["attempt_no"],
            "draft": None,
            "decisions": [],
            "dispatch": None,
        }
        if draft is not None:
            amount = self._effective_amount(complaint_id, run_id, draft)
            reasons = self.effective_reasons(draft, amount)
            acked = self._acknowledged(run_id)
            letter = self._app.execute(
                "SELECT letter_id FROM letters WHERE draft_ref = %s",
                (draft["payload"]["letter"]["draft_ref"],),
            ).fetchone()
            versions: list[dict[str, Any]] = []
            if letter is not None:
                versions = self._app.execute(
                    "SELECT version_no, body, author_role, created_at FROM letter_versions "
                    "WHERE letter_id = %s ORDER BY version_no",
                    (letter["letter_id"],),
                ).fetchall()
            overrides = self._app.execute(
                "SELECT override_id, amount_before_gbp, amount_after_gbp, justification, reviewer_role, "
                "created_at FROM redress_overrides WHERE complaint_id = %s AND run_id = %s "
                "ORDER BY created_at, override_id",
                (complaint_id, run_id),
            ).fetchall()
            package = draft["payload"]["redress_package"]
            out["draft"] = {
                "stp": draft["payload"]["stp"],
                "hard_stops": draft["payload"]["hard_stops"],
                "decision_pathways_available": draft["payload"]["decision_pathways_available"],
                "proposed_redress_gbp": float(_num(package["amount_gbp"])),
                "effective_redress_gbp": float(amount),
                "band": package["band"],
                "required_authority": package["required_authority"],
                "review_reasons": reasons,
                "acknowledged_reasons": [r for r in reasons if r in acked],
                "unacknowledged_reasons": [r for r in reasons if r not in acked],
                "letter": {
                    "draft_ref": draft["payload"]["letter"]["draft_ref"],
                    "tone": draft["payload"]["letter"]["tone"],
                    "versions": [
                        {
                            "version_no": v["version_no"],
                            "body": v["body"],
                            "author_role": v["author_role"],
                            "created_at": v["created_at"].isoformat(),
                        }
                        for v in versions
                    ],
                },
                "overrides": [
                    {
                        "override_id": str(o["override_id"]),
                        "amount_before_gbp": float(o["amount_before_gbp"]),
                        "amount_after_gbp": float(o["amount_after_gbp"]),
                        "justification": o["justification"],
                        "reviewer_role": o["reviewer_role"],
                        "created_at": o["created_at"].isoformat(),
                    }
                    for o in overrides
                ],
            }
        out["decisions"] = [
            {
                "decision_id": str(d["decision_id"]),
                "pathway": d["pathway"],
                "reviewer_role": d["reviewer_role"],
                "decided_at": d["decided_at"].isoformat(),
            }
            for d in self._app.execute(
                "SELECT decision_id, pathway, reviewer_role, decided_at FROM review_decisions "
                "WHERE complaint_id = %s ORDER BY decided_at, decision_id",
                (complaint_id,),
            ).fetchall()
        ]
        disp = self._app.execute(
            "SELECT status, notification_ref, dispatched_at, attempt_no FROM dispatches "
            "WHERE complaint_id = %s ORDER BY attempt_no DESC LIMIT 1",
            (complaint_id,),
        ).fetchone()
        if disp is not None:
            out["dispatch"] = {
                "status": disp["status"],
                "notification_ref": disp["notification_ref"],
                "attempt_no": disp["attempt_no"],
                "dispatched_at": disp["dispatched_at"].isoformat(),
            }
        return out

    # -- acknowledgements ------------------------------------------------------------------------------
    def acknowledge(self, who: Principal, complaint_id: str, reasons: list[str]) -> list[str]:
        with tx(self._app):
            case = self._lock_case(complaint_id)
            _, _, valid = self._require_pending(case)
            if not reasons or not set(reasons) <= set(valid):
                raise ReviewError(422, "Invalid request", "unknown_reason")
            self._audit(
                who,
                case,
                "reasons_acknowledged",
                {"run_id": str(case["current_run_id"]), "reasons": order_reasons(reasons)},
                "reviewer_acknowledged_reasons",
            )
            for reason in order_reasons(reasons):
                self._app.execute(
                    "INSERT INTO reason_acknowledgements (run_id, complaint_id, reason, reviewer_role, "
                    "reviewer_subject) VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                    (case["current_run_id"], complaint_id, reason, who.role, who.subject),
                )
            acked = self._acknowledged(case["current_run_id"])
        return [r for r in valid if r in acked]

    # -- redress override ------------------------------------------------------------------------------
    def override_redress(
        self, who: Principal, complaint_id: str, amount: Decimal, justification: str
    ) -> dict[str, Any]:
        text = sanitise_text(justification, max_len=MAX_REASON_CHARS)
        if not text:
            raise ReviewError(422, "Invalid request", "justification_required")  # BR-14
        override_id = str(uuid.uuid4())
        with tx(self._app):
            case = self._lock_case(complaint_id)
            draft, before, _ = self._require_pending(case)
            self._audit(
                who,
                case,
                "redress_override",
                {
                    "override_id": override_id,
                    "justification_ref": f"JUS-{override_id}",
                    "reviewer_role": who.role,
                    "run_id": str(case["current_run_id"]),
                },
                "reviewer_override_recorded",
            )
            self._app.execute(
                "INSERT INTO redress_overrides (override_id, complaint_id, run_id, amount_before_gbp, "
                "amount_after_gbp, justification, reviewer_role, reviewer_subject) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    override_id,
                    complaint_id,
                    case["current_run_id"],
                    before,
                    amount,
                    text,
                    who.role,
                    who.subject,
                ),
            )
        # The stored Draft handoff is never modified; the effective amount is derived (T-2.8).
        return {
            "override_id": override_id,
            "effective_redress_gbp": float(amount),
            "review_reasons": self.effective_reasons(draft, amount),
        }

    # -- letter edit -----------------------------------------------------------------------------------
    def edit_letter(self, who: Principal, complaint_id: str, body: str) -> dict[str, Any]:
        text = sanitise_text(body, max_len=MAX_LETTER_CHARS)
        if not text:
            raise ReviewError(422, "Invalid request", "letter_body_required")
        with tx(self._app):
            case = self._lock_case(complaint_id)
            draft, _, _ = self._require_pending(case)
            draft_ref = draft["payload"]["letter"]["draft_ref"]
            letter = self._app.execute(
                "SELECT letter_id FROM letters WHERE draft_ref = %s AND complaint_id = %s FOR UPDATE",
                (draft_ref, complaint_id),
            ).fetchone()
            if letter is None:
                raise conflict("letter_missing")
            version = int(
                one(
                    self._app.execute(
                        "SELECT COALESCE(MAX(version_no), 0) + 1 AS n FROM letter_versions "
                        "WHERE letter_id = %s",
                        (letter["letter_id"],),
                    ).fetchone()
                )["n"]
            )
            self._audit(
                who,
                case,
                "letter_edit",
                {"draft_ref": draft_ref, "version_no": version, "reviewer_role": who.role},
                "reviewer_letter_version_saved",
            )
            self._app.execute(
                "INSERT INTO letter_versions (letter_id, version_no, body, author_role) "
                "VALUES (%s, %s, %s, %s)",
                (letter["letter_id"], version, text, who.role),
            )
        return {"draft_ref": draft_ref, "version_no": version, "author_role": who.role}

    # -- decisions -------------------------------------------------------------------------------------
    def decide(self, who: Principal, complaint_id: str, pathway: str, reason: str | None) -> dict[str, Any]:
        if pathway not in PATHWAYS:
            raise ReviewError(422, "Invalid request", "unknown_pathway")
        if pathway == "approve_dispatch":
            return self._approve(who, complaint_id)
        clean = sanitise_text(reason or "", max_len=MAX_REASON_CHARS)
        if not clean:
            raise ReviewError(422, "Invalid request", "reason_required")  # DR-13, DR-23
        if pathway == "escalate_investigations":
            return self._escalate(who, complaint_id, clean)
        return self._retriage(who, complaint_id, clean)

    def _record_decision(
        self, who: Principal, case: dict[str, Any], pathway: str, reason: str | None, acked: list[str]
    ) -> str:
        decision_id = str(uuid.uuid4())
        self._audit(
            who,
            case,
            "review_decision",
            {
                "decision_id": decision_id,
                "pathway": pathway,
                "reviewer_role": who.role,
                "run_id": str(case["current_run_id"]),
                "reason_ref": f"RSN-{decision_id}" if reason else None,
            },
            "human_decision_recorded",
        )
        self._app.execute(
            "INSERT INTO review_decisions (decision_id, complaint_id, run_id, pathway, reviewer_role, "
            "reviewer_subject, reason_ref, acknowledged_reasons) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (
                decision_id,
                case["complaint_id"],
                case["current_run_id"],
                pathway,
                who.role,
                who.subject,
                reason,
                acked,
            ),  # fmt: skip
        )
        return decision_id

    def _escalate(self, who: Principal, complaint_id: str, reason: str) -> dict[str, Any]:
        with tx(self._app):
            case = self._lock_case(complaint_id)
            check_transition(case["status"], "Investigations")
            decision_id = self._record_decision(who, case, "escalate_investigations", reason, [])
            self._app.execute(
                "UPDATE complaints SET status = 'Investigations' WHERE complaint_id = %s", (complaint_id,)
            )
        return {"decision_id": decision_id, "status": "Investigations"}

    def _retriage(self, who: Principal, complaint_id: str, reason: str) -> dict[str, Any]:
        with tx(self._app):
            case = self._lock_case(complaint_id)
            check_transition(case["status"], "Received")
            decision_id = self._record_decision(who, case, "request_retriage", reason, [])
            self._app.execute(
                "UPDATE complaints SET status = 'Received' WHERE complaint_id = %s", (complaint_id,)
            )
        prior = str(case["current_run_id"])
        result: RunResult = Orchestrator(
            self._app, self._audit_conn, faults=self._faults, clock=self._clock
        ).run_case(complaint_id, retriage_reason=f"RSN-{decision_id}", prior_run_id=prior)
        return {
            "decision_id": decision_id,
            "status": result.complaint_status,
            "run_id": result.run_id,
            "attempt_no": result.attempt_no,
            "prior_run_id": prior,
        }

    def _approve(self, who: Principal, complaint_id: str) -> dict[str, Any]:
        try:
            with tx(self._app):
                case = self._lock_case(complaint_id)
                _, _, reasons = self._require_pending(case)
                check_transition(case["status"], "Dispatched")
                if not set(reasons) <= self._acknowledged(case["current_run_id"]):
                    raise conflict("reasons_not_acknowledged")  # DR-17, TC-11
                decision_id = self._record_decision(who, case, "approve_dispatch", None, reasons)
        except AuditWriteError:
            self._record_exception(complaint_id)
            raise
        attempt = int(case["attempt_no"])
        run_id = str(case["current_run_id"])
        try:
            ref = NotificationService(self._app, self._faults).send(
                caller=CALLER,
                run_id=run_id,
                complaint_id=complaint_id,
                attempt_no=attempt,
                decision_id=decision_id,
            )
        except ToolError as exc:
            self._app.execute(
                "INSERT INTO dispatches (complaint_id, attempt_no, decision_id, status) "
                "VALUES (%s, %s, %s, 'failed') ON CONFLICT (complaint_id, attempt_no) DO UPDATE "
                "SET decision_id = EXCLUDED.decision_id WHERE dispatches.status = 'failed'",
                (complaint_id, attempt, decision_id),
            )
            raise DispatchFailedError from exc
        with tx(self._app):
            case = self._lock_case(complaint_id)
            check_transition(case["status"], "Dispatched")
            self._audit(
                who,
                case,
                "dispatch",
                {"decision_id": decision_id, "notification_ref": ref, "attempt_no": attempt},
                "dispatch_recorded_after_human_decision",
            )
            # Idempotent per (complaint, attempt): a retry after a failed send updates the failed row only.
            self._app.execute(
                "INSERT INTO dispatches (complaint_id, attempt_no, decision_id, notification_ref, status) "
                "VALUES (%s, %s, %s, %s, 'sent') ON CONFLICT (complaint_id, attempt_no) DO UPDATE "
                "SET decision_id = EXCLUDED.decision_id, notification_ref = EXCLUDED.notification_ref, "
                "status = 'sent' WHERE dispatches.status = 'failed'",
                (complaint_id, attempt, decision_id, ref),
            )
            self._app.execute(
                "UPDATE complaints SET status = 'Dispatched' WHERE complaint_id = %s", (complaint_id,)
            )
        return {"decision_id": decision_id, "status": "Dispatched", "notification_ref": ref}

    def _record_exception(self, complaint_id: str) -> None:
        """The case never left review; the row is informational (state ``closed``), not a queue entry."""
        row = self._app.execute(
            "SELECT current_run_id FROM complaints WHERE complaint_id = %s", (complaint_id,)
        ).fetchone()
        self._app.execute(
            "INSERT INTO exception_queue (complaint_id, run_id, code, state) "
            "VALUES (%s, %s, 'audit_write_failed', 'closed')",
            (complaint_id, None if row is None else row["current_run_id"]),
        )

    # -- exceptions and alerts -------------------------------------------------------------------------
    def return_to_review(self, who: Principal, exception_id: str) -> dict[str, Any]:
        with tx(self._app):
            exc = self._app.execute(
                "SELECT exception_id, complaint_id, state FROM exception_queue WHERE exception_id = %s "
                "FOR UPDATE",
                (exception_id,),
            ).fetchone()
            if exc is None:
                raise ReviewError(404, "Not found", "exception_not_found")
            case = self._lock_case(exc["complaint_id"])
            if exc["state"] != "open":
                raise conflict("exception_not_open")
            check_transition(case["status"], "PendingHumanReview")
            self._audit(
                who,
                case,
                "exception_returned_to_review",
                {"exception_id": exception_id, "reviewer_role": who.role},
                "exception_returned_to_review",
            )
            self._app.execute(
                "UPDATE exception_queue SET state = 'returned_to_review', updated_at = now() "
                "WHERE exception_id = %s",
                (exception_id,),
            )
            self._app.execute(
                "UPDATE complaints SET status = 'PendingHumanReview' WHERE complaint_id = %s",
                (exc["complaint_id"],),
            )
        return {
            "exception_id": exception_id,
            "complaint_id": exc["complaint_id"],
            "status": "PendingHumanReview",
        }

    def acknowledge_alert(self, who: Principal, alert_id: str) -> dict[str, Any]:
        with tx(self._app):
            alert = self._app.execute(
                "SELECT alert_id, complaint_id, acknowledged_by FROM alerts WHERE alert_id = %s FOR UPDATE",
                (alert_id,),
            ).fetchone()
            if alert is None:
                raise ReviewError(404, "Not found", "alert_not_found")
            if alert["acknowledged_by"] is not None:
                raise conflict("alert_already_acknowledged")
            case = self._lock_case(alert["complaint_id"])
            self._audit(
                who,
                case,
                "alert_acknowledged",
                {"alert_id": alert_id, "reviewer_role": who.role},
                "alert_acknowledged",
            )
            self._app.execute(
                "UPDATE alerts SET acknowledged_by = %s, acknowledged_at = now() WHERE alert_id = %s",
                (f"{who.role}:{who.subject}", alert_id),
            )
        return {"alert_id": alert_id, "acknowledged": True}
