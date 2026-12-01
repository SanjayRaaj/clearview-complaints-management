"""Orchestrator (DR-22): runs Triage -> Evidence -> Policy -> Draft sequentially for one complaint.

Responsibilities (plan AD-02, constitution sec. 6):
  * every handoff is schema-validated by the agent AND stored with ``valid = true`` only if it validates;
  * an audit record is written by each agent before its handoff (INV-06);
  * any failure (``AgentFailure`` or an unexpected error) puts the case in the exception queue;
    a failed case is never dispatched;
  * the case ends in ``PendingHumanReview`` - nothing is dispatched here (DS-01, auto-dispatch disabled);
  * a re-triage creates a NEW attempt and keeps the earlier one (DR-13).
Only generic codes are stored or returned; no stack traces, no complaint content.
"""

from __future__ import annotations

import logging
import os
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Final

import psycopg
from psycopg.types.json import Jsonb

from agents import draft, evidence, policy, triage
from agents.common import AgentFailure
from backend.app import demo_knowledge as K
from backend.app.db import PgAudit, PgCallLog, PgEvidence, PgLetters, category_for, demo_controls, one, tx
from backend.app.mock_servers import make_knowledge
from backend.app.tools import FaultPlan, ToolBelt

log = logging.getLogger("clearview.orchestrator")
Conn = psycopg.Connection[dict[str, Any]]

AGENT_ORDER: Final[tuple[str, ...]] = ("triage-agent", "evidence-agent", "policy-agent", "draft-agent")
STEP_STATUS: Final[dict[str, str]] = {
    "triage-agent": "Triaged",
    "evidence-agent": "EvidenceCompiled",
    "policy-agent": "PolicyDetermined",
    "draft-agent": "Drafted",
}
RUNNABLE: Final[frozenset[str]] = frozenset({"Received"})


def demo_clock() -> datetime:
    """DR-07: configurable demo clock. ``DEMO_NOW`` (ISO-8601, UTC) pins it; otherwise real time."""
    pinned = os.environ.get("DEMO_NOW")
    if pinned:
        return datetime.fromisoformat(pinned.replace("Z", "+00:00")).astimezone(UTC)
    return datetime.now(UTC)


def sentiment_band(score: float | None) -> str | None:
    if score is None:
        return None
    if score < K.SENTIMENT_NEGATIVE_BELOW:
        return "negative"
    return "positive" if score > K.SENTIMENT_POSITIVE_ABOVE else "neutral"


class CaseNotRunnableError(Exception):
    """The complaint is unknown, already running, or not in a runnable state."""


@dataclass
class RunResult:
    run_id: str
    attempt_no: int
    correlation_id: str
    status: str  # completed | completed_with_gaps | failed
    complaint_status: str
    handoffs: dict[str, dict[str, Any]] = field(default_factory=dict)
    failure: dict[str, Any] | None = None


class Orchestrator:
    def __init__(
        self,
        app: Conn,
        audit: Conn,
        *,
        faults: FaultPlan | None = None,
        clock: Callable[[], datetime] = demo_clock,
    ) -> None:
        self._app = app
        self._audit = PgAudit(audit)
        self._faults = faults or FaultPlan()
        self._clock = clock

    # -- public ------------------------------------------------------------------------------------
    def run_case(
        self,
        complaint_id: str,
        *,
        retriage_reason: str | None = None,
        prior_run_id: str | None = None,
    ) -> RunResult:
        run_id, attempt, correlation_id, complaint = self._open_run(
            complaint_id, retriage_reason, prior_run_id
        )
        result = RunResult(run_id, attempt, correlation_id, "failed", "Received")
        controls = demo_controls(self._app, complaint_id)
        faults = self._faults.with_case(controls)  # DR-24: per-case faults, only when injection is on
        knowledge = make_knowledge(controls, category_for(self._app))
        letters = PgLetters(self._app, run_id)
        evidence_store = PgEvidence(self._app)
        now = self._clock()
        previous: dict[str, Any] | None = None
        current_agent = "triage-agent"
        try:
            for agent_id in AGENT_ORDER:
                current_agent = agent_id
                agent_run_id = self._start_agent(run_id, agent_id)
                tools = ToolBelt(
                    agent_id=agent_id,
                    run_id=run_id,
                    correlation_id=correlation_id,
                    complaint_id=complaint_id,
                    evidence=evidence_store,
                    knowledge=knowledge,
                    audit=self._audit,
                    call_log=PgCallLog(self._app),
                    faults=faults,
                    agent_run_id=agent_run_id,
                )
                if agent_id == "triage-agent":
                    inp = triage.ComplaintInput(
                        complaint_id=complaint_id,
                        channel=complaint["channel"],
                        received_at=complaint["received_at"],
                        complaint_text=complaint["complaint_text"],
                        correlation_id=correlation_id,
                        retriage_reason_ref="reviewer-reason" if retriage_reason else None,
                        prior_run_ref=prior_run_id,
                    )
                    handoff = triage.run(inp, tools, now=now)
                elif agent_id == "evidence-agent":
                    handoff = evidence.run(_need(previous), tools, now=now)
                elif agent_id == "policy-agent":
                    handoff = policy.run(_need(previous), tools, now=now)
                else:
                    handoff = draft.run(_need(previous), tools, letters, now=now)
                self._store_handoff(agent_run_id, agent_id, handoff, now)
                self._project(complaint_id, run_id, agent_id, handoff)
                result.handoffs[agent_id] = handoff
                previous = handoff
        except AgentFailure as exc:
            return self._fail(result, current_agent, exc.code, exc.audit_ref)
        except Exception:  # noqa: BLE001 - nothing internal may leak; detail goes to the server log only
            log.exception("orchestrator_error")
            return self._fail(result, current_agent, "orchestrator_error", None)

        final = result.handoffs["draft-agent"]
        result.status = final["status"]
        result.complaint_status = "PendingHumanReview"
        with tx(self._app):
            self._app.execute(
                "UPDATE pipeline_runs SET status = %s, ended_at = now() WHERE run_id = %s",
                (result.status, run_id),
            )
            self._app.execute(
                "UPDATE complaints SET status = 'PendingHumanReview' WHERE complaint_id = %s", (complaint_id,)
            )
        return result

    # -- run bookkeeping ---------------------------------------------------------------------------
    def _open_run(
        self, complaint_id: str, reason: str | None, prior_run_id: str | None
    ) -> tuple[str, int, str, dict[str, Any]]:
        with tx(self._app):
            row = self._app.execute(
                "SELECT complaint_id, channel, received_at, complaint_text, status FROM complaints "
                "WHERE complaint_id = %s FOR UPDATE",
                (complaint_id,),
            ).fetchone()
            if row is None or row["status"] not in RUNNABLE:
                raise CaseNotRunnableError
            if self._app.execute(
                "SELECT 1 FROM pipeline_runs WHERE complaint_id = %s AND status IN ('queued','running')",
                (complaint_id,),
            ).fetchone():
                raise CaseNotRunnableError
            attempt = int(
                one(
                    self._app.execute(
                        "SELECT COALESCE(MAX(attempt_no), 0) + 1 AS n FROM pipeline_runs "
                        "WHERE complaint_id = %s",
                        (complaint_id,),
                    ).fetchone()
                )["n"]
            )
            if attempt > 1 and prior_run_id is None:
                prior = self._app.execute(
                    "SELECT run_id FROM pipeline_runs WHERE complaint_id = %s "
                    "ORDER BY attempt_no DESC LIMIT 1",
                    (complaint_id,),
                ).fetchone()
                prior_run_id = str(prior["run_id"]) if prior else None
            created = one(
                self._app.execute(
                    "INSERT INTO pipeline_runs (complaint_id, attempt_no, status, started_at, "
                    "retriage_reason_ref, prior_run_id) VALUES (%s, %s, 'running', now(), %s, %s) "
                    "RETURNING run_id, correlation_id",
                    (complaint_id, attempt, reason, prior_run_id),
                ).fetchone()
            )
            run_id = str(created["run_id"])
            self._app.execute(
                "UPDATE complaints SET current_run_id = %s WHERE complaint_id = %s", (run_id, complaint_id)
            )
        return run_id, attempt, str(created["correlation_id"]), row

    def _start_agent(self, run_id: str, agent_id: str) -> str:
        row = one(
            self._app.execute(
                "INSERT INTO agent_runs (run_id, agent_id, status, started_at) "
                "VALUES (%s, %s, 'running', now()) RETURNING agent_run_id",
                (run_id, agent_id),
            ).fetchone()
        )
        return str(row["agent_run_id"])

    def _store_handoff(
        self, agent_run_id: str, agent_id: str, handoff: dict[str, Any], now: datetime
    ) -> None:
        schema_name = agent_id.removesuffix("-agent")
        with tx(self._app):
            self._app.execute(
                "INSERT INTO handoffs (agent_run_id, schema_name, payload, valid) VALUES (%s, %s, %s, true)",
                (agent_run_id, schema_name, Jsonb(handoff)),
            )
            self._app.execute(
                "UPDATE agent_runs SET status = %s, completed_at = now(), confidence = %s "
                "WHERE agent_run_id = %s",
                (handoff["status"], handoff["confidence"], agent_run_id),
            )

    def _project(self, complaint_id: str, run_id: str, agent_id: str, handoff: dict[str, Any]) -> None:
        """Denormalised projection for filtering only; the stored handoffs remain the source of truth."""
        with tx(self._app):
            if agent_id == "triage-agent":
                pay, flags = handoff["payload"], handoff["flags"]
                score = pay["sentiment"]["score"]
                self._app.execute(
                    "UPDATE complaints SET category = %s, priority = %s, sentiment_score = %s, "
                    "sentiment_band = %s, vulnerability_status = %s, flag_vulnerable = %s, "
                    "flag_legal_threat = %s, flag_fca_deadline_lt_48h = %s, redress_amount_gbp = NULL "
                    "WHERE complaint_id = %s",
                    (
                        pay["intent"]["category"],
                        pay["priority"]["tier"],
                        score,
                        sentiment_band(score),
                        pay["vulnerability"]["status"],
                        flags["vulnerable"],
                        flags["legal_threat"],
                        flags["fca_deadline_lt_48h"],
                        complaint_id,
                    ),
                )
                self._raise_alerts(complaint_id, handoff)
            elif agent_id == "policy-agent":
                self._app.execute(
                    "UPDATE complaints SET redress_amount_gbp = %s WHERE complaint_id = %s",
                    (handoff["payload"]["redress"]["amount_gbp"], complaint_id),
                )
            self._app.execute(
                "UPDATE complaints SET status = %s WHERE complaint_id = %s",
                (STEP_STATUS[agent_id], complaint_id),
            )

    def _raise_alerts(self, complaint_id: str, triage_handoff: dict[str, Any]) -> None:
        flags = triage_handoff["flags"]
        types = [
            ("vulnerable", flags["vulnerable"]),
            ("vulnerability_undetermined", triage_handoff["payload"]["vulnerability"]["status"] == "unknown"),
            ("legal_threat", flags["legal_threat"]),
            ("fca_deadline_lt_48h", flags["fca_deadline_lt_48h"]),
        ]
        for alert_type, raised in types:
            if raised:  # one open alert per type and complaint
                self._app.execute(
                    "INSERT INTO alerts (alert_type, complaint_id) SELECT %s, %s WHERE NOT EXISTS ("
                    "SELECT 1 FROM alerts WHERE complaint_id = %s AND alert_type = %s "
                    "AND acknowledged_by IS NULL)",
                    (alert_type, complaint_id, complaint_id, alert_type),
                )

    def _fail(self, result: RunResult, agent_id: str, code: str, audit_ref: str | None) -> RunResult:
        """Exception queue (FR-41). The failed case is never dispatched."""
        complaint_id = str(
            one(
                self._app.execute(
                    "SELECT complaint_id FROM pipeline_runs WHERE run_id = %s", (result.run_id,)
                ).fetchone()
            )["complaint_id"]
        )
        with tx(self._app):
            self._app.execute(
                "UPDATE agent_runs SET status = 'failed', completed_at = now() "
                "WHERE run_id = %s AND agent_id = %s AND status = 'running'",
                (result.run_id, agent_id),
            )
            self._app.execute(
                "UPDATE pipeline_runs SET status = 'failed', ended_at = now() WHERE run_id = %s",
                (result.run_id,),
            )
            self._app.execute(
                "INSERT INTO exception_queue (complaint_id, run_id, code, agent_id, audit_ref) "
                "VALUES (%s, %s, %s, %s, %s)",
                (complaint_id, result.run_id, code, agent_id, audit_ref),
            )
            self._app.execute(
                "UPDATE complaints SET status = 'ExceptionQueue' WHERE complaint_id = %s", (complaint_id,)
            )
        result.status = "failed"
        result.complaint_status = "ExceptionQueue"
        result.failure = {
            "agent_failure": {
                "agent_id": agent_id,
                "complaint_id": complaint_id,
                "correlation_id": result.correlation_id,
                "code": code,
                "audit_ref": audit_ref,
            }
        }
        return result


def _need(handoff: dict[str, Any] | None) -> dict[str, Any]:
    if handoff is None:
        raise AgentFailure("orchestrator", "invalid_input", complaint_id=None, correlation_id=None)
    return handoff


def new_correlation_id() -> str:
    return str(uuid.uuid4())
