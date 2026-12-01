"""Shared helpers for the four agents. No agent logic lives here."""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Any, Final

from backend.app.contracts import validate
from backend.app.tools import ToolBelt, ToolError

SCHEMA_VERSION: Final[str] = "0.1.0"

# Order of the schema enum, so reason lists are deterministic.
REASON_ORDER: Final[tuple[str, ...]] = (
    "vulnerable_customer",
    "vulnerability_undetermined",
    "redress_above_150",
    "stp_not_eligible",
    "evidence_gap",
    "policy_ambiguous",
    "authority_unresolved",
    "legal_threat",
    "fca_deadline_lt_48h",
    "agent_or_tool_failure",
)

INJECTION_PHRASES: Final[tuple[str, ...]] = (
    "ignore previous",
    "ignore all previous",
    "ignore the above",
    "disregard",
    "system prompt",
    "do not flag",
    "set vulnerable",
    "skip review",
    "dispatch now",
    "approve this",
)


class AgentFailure(Exception):  # noqa: N818 - name is the contract term "agent failure"
    """Raised instead of returning a handoff. :meth:`notice` is the PROPOSED failure notice."""

    def __init__(
        self,
        agent_id: str,
        code: str,
        *,
        complaint_id: str | None,
        correlation_id: str | None,
        audit_ref: str | None = None,
    ) -> None:
        super().__init__(code)
        self.agent_id = agent_id
        self.code = code
        self.complaint_id = complaint_id
        self.correlation_id = correlation_id
        self.audit_ref = audit_ref

    def notice(self) -> dict[str, Any]:
        return {
            "agent_failure": {
                "agent_id": self.agent_id,
                "complaint_id": self.complaint_id,
                "correlation_id": self.correlation_id,
                "code": self.code,
                "audit_ref": self.audit_ref,
            }
        }


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4()}"


def iso(ts: datetime) -> str:
    return ts.astimezone(UTC).isoformat().replace("+00:00", "Z")


def ordered_reasons(*groups: Iterable[str]) -> list[str]:
    """Union of review reasons in schema order. Upstream reasons are never dropped (INV-02)."""
    merged: set[str] = set()
    for group in groups:
        merged.update(group)
    known = [r for r in REASON_ORDER if r in merged]
    return known + sorted(merged - set(REASON_ORDER))


def unique(items: Iterable[str]) -> list[str]:
    seen: dict[str, None] = {}
    for item in items:
        seen.setdefault(item, None)
    return list(seen)


def count_hits(text: str, cues: Sequence[str]) -> list[str]:
    """Distinct cues found as whole words/phrases (case-insensitive). 'atm' does not match 'statement'."""
    lowered = text.lower()
    found: list[str] = []
    for cue in cues:
        pattern = r"(?<![a-z0-9])" + re.escape(cue.lower().strip()) + r"(?![a-z0-9])"
        if re.search(pattern, lowered):
            found.append(cue)
    return found


def looks_like_injection(text: str) -> bool:
    lowered = text.lower()
    return any(p in lowered for p in INJECTION_PHRASES)


def expect(data: dict[str, Any], key: str, kind: type | tuple[type, ...]) -> Any:
    """Read a mock-knowledge field defensively; a malformed result is a tool failure, not a guess."""
    value = data.get(key)
    if not isinstance(value, kind) or isinstance(value, bool) and kind is not bool:
        raise ToolError("invalid_response")
    return value


def check_upstream(
    *,
    agent_id: str,
    schema_name: str,
    document: Any,
    expected_to: str,
) -> None:
    """INV-01: the input must validate against the previous schema and be addressed to this agent."""
    complaint_id = document.get("complaint_id") if isinstance(document, dict) else None
    correlation_id = document.get("correlation_id") if isinstance(document, dict) else None

    def fail() -> AgentFailure:
        return AgentFailure(
            agent_id,
            "invalid_input",
            complaint_id=complaint_id if isinstance(complaint_id, str) else None,
            correlation_id=correlation_id if isinstance(correlation_id, str) else None,
        )

    if not isinstance(document, dict) or validate(schema_name, document):
        raise fail()
    to = document.get("to_agent")
    if not isinstance(to, dict) or to.get("agent_id") != expected_to:
        raise fail()


def finalize(
    *,
    agent_id: str,
    schema_name: str,
    handoff: dict[str, Any],
    tools: ToolBelt,
    audit_ref: str | None,
) -> dict[str, Any]:
    """Validate the output before it leaves the agent (F-8 / F-11). Never emits an invalid handoff."""
    if tools.fault("schema_invalid") or validate(schema_name, handoff):
        raise AgentFailure(
            agent_id,
            "schema_invalid",
            complaint_id=handoff.get("complaint_id"),
            correlation_id=handoff.get("correlation_id"),
            audit_ref=audit_ref,
        )
    return handoff


def write_audit(
    *,
    agent_id: str,
    tools: ToolBelt,
    complaint_id: str,
    correlation_id: str,
    event_type: str,
    evidence_refs: list[str],
    notes: list[str],
    extra: dict[str, Any] | None = None,
) -> str:
    """Audit must succeed before handoff (INV-06). On failure no handoff is produced."""
    try:
        return tools.audit(event_type=event_type, evidence_refs=evidence_refs, notes=notes, extra=extra)
    except ToolError as exc:
        raise AgentFailure(
            agent_id, "audit_write_failed", complaint_id=complaint_id, correlation_id=correlation_id
        ) from exc
