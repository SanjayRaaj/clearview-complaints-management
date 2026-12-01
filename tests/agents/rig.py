"""Test rig: wires the four agents to in-memory mock tools. No database needed."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from agents import draft, evidence, policy, triage
from backend.app.mock_servers import (
    InMemoryAudit,
    InMemoryCallLog,
    InMemoryEvidence,
    InMemoryLetters,
    make_knowledge,
)
from backend.app.tools import FaultPlan, ToolBelt

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
RECORDS: dict[str, list[dict[str, Any]]] = {
    "t24_transactions": [{"record_ref": "T24-0001"}],
    "cams_card_disputes": [{"record_ref": "CAMS-0001"}],
    "crm_case_history": [{"record_ref": "CRM-0001"}],
    "call_transcripts": [{"record_ref": "VER-0001"}],
}
DUPLICATE_TEXT = "I was charged twice for the same fee on my account."


@dataclass
class Rig:
    controls: dict[str, Any] = field(default_factory=dict)
    data: dict[str, list[dict[str, Any]]] = field(
        default_factory=lambda: {k: list(v) for k, v in RECORDS.items()}
    )
    unavailable: set[str] = field(default_factory=set)
    faults: FaultPlan = field(default_factory=FaultPlan)
    redress_override: float | None = None
    audit_fail: bool = False
    letters_fail: bool = False
    complaint_id: str = "CMP-0001"
    correlation_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    category: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.audit = InMemoryAudit(fail=self.audit_fail)
        self.calls = InMemoryCallLog()
        self.letters = InMemoryLetters(fail=self.letters_fail)
        self.store = InMemoryEvidence(self.data, self.unavailable)

    def knowledge(self) -> Any:
        base = make_knowledge(self.controls, self.category.get)

        def serve(purpose: str, request: dict[str, Any]) -> dict[str, Any]:
            result = base(purpose, request)
            if purpose == "redress_rule" and self.redress_override is not None:
                return {"amount_gbp": self.redress_override}
            return result

        return serve

    def belt(self, agent_id: str) -> ToolBelt:
        return ToolBelt(
            agent_id=agent_id,
            run_id=None,
            correlation_id=self.correlation_id,
            complaint_id=self.complaint_id,
            evidence=self.store,
            knowledge=self.knowledge(),
            audit=self.audit,
            call_log=self.calls,
            faults=self.faults,
            agent_run_id=f"AR-{agent_id}",
        )

    def complaint(
        self,
        text: str = DUPLICATE_TEXT,
        channel: str = "Email",
        received_at: datetime | None = None,
    ) -> triage.ComplaintInput:
        return triage.ComplaintInput(
            complaint_id=self.complaint_id,
            channel=channel,
            received_at=received_at or NOW - timedelta(days=1),
            complaint_text=text,
            correlation_id=self.correlation_id,
        )


@dataclass
class Outcome:
    triage: dict[str, Any]
    evidence: dict[str, Any]
    policy: dict[str, Any]
    draft: dict[str, Any]

    def all(self) -> list[dict[str, Any]]:
        return [self.triage, self.evidence, self.policy, self.draft]


def run_pipeline(rig: Rig, text: str = DUPLICATE_TEXT, **kwargs: Any) -> Outcome:
    t = triage.run(rig.complaint(text, **kwargs), rig.belt("triage-agent"), now=NOW)
    rig.category[rig.correlation_id] = t["payload"]["intent"]["category"]
    e = evidence.run(t, rig.belt("evidence-agent"), now=NOW)
    p = policy.run(e, rig.belt("policy-agent"), now=NOW)
    d = draft.run(p, rig.belt("draft-agent"), rig.letters, now=NOW)
    return Outcome(t, e, p, d)


def reasons(handoff: Mapping[str, Any]) -> set[str]:
    return set(handoff["human_review_reasons"])
