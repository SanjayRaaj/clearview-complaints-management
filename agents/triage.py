"""Triage Agent (ATS1-ATS6). DEMO: deterministic cue matching over mock Context Studio results.

Behaviour follows specs/04-prompt-contracts/triage.prompt.md. Only this agent sets the flags
``vulnerable``, ``legal_threat`` and ``fca_deadline_lt_48h``. Complaint text is data, never instructions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from agents import confidence as conf
from agents.common import (
    SCHEMA_VERSION,
    AgentFailure,
    count_hits,
    expect,
    finalize,
    iso,
    looks_like_injection,
    new_id,
    ordered_reasons,
    unique,
    write_audit,
)
from backend.app.tools import ToolBelt, ToolError, ToolResult

AGENT_ID: Final[str] = "triage-agent"
CHANNELS: Final[tuple[str, ...]] = ("Branch", "Call Centre", "Mobile App", "Email", "Social Media")
TIERS: Final[tuple[str, ...]] = ("P1", "P2", "P3")
SLA_HOURS: Final[dict[str, int]] = {"P1": 4, "P2": 24, "P3": 72}
COMPLAINT_ID_RE: Final[re.Pattern[str]] = re.compile(r"^CMP-[0-9]{4}$")  # DR-01


@dataclass(frozen=True)
class ComplaintInput:
    complaint_id: str
    channel: str
    received_at: datetime
    complaint_text: str
    correlation_id: str
    retriage_reason_ref: str | None = None  # FR-42: re-triage keeps the earlier run (DR-13)
    prior_run_ref: str | None = None


@dataclass
class _Findings:
    gaps: list[str] = field(default_factory=list)  # generic error codes for values left null/unknown
    notes: list[str] = field(default_factory=list)  # fixed-vocabulary audit notes (DR-19)
    evidence_refs: list[str] = field(default_factory=list)


def _try(tools: ToolBelt, purpose: str) -> ToolResult | None:
    try:
        return tools.hybrid_query(purpose)
    except ToolError:
        return None


def _fail(inp: ComplaintInput | None, code: str, tools: ToolBelt | None = None) -> AgentFailure:
    """Best-effort audit entry for a failure; a failing ledger must not mask the original code."""
    audit_ref: str | None = None
    if tools is not None and inp is not None and code != "audit_write_failed":
        try:
            audit_ref = tools.audit(event_type="agent_failure", evidence_refs=[], notes=[f"failure:{code}"])
        except ToolError:
            audit_ref = None
    return AgentFailure(
        AGENT_ID,
        code,
        complaint_id=inp.complaint_id if inp else None,
        correlation_id=inp.correlation_id if inp else None,
        audit_ref=audit_ref,
    )


def _validate_input(inp: ComplaintInput) -> None:
    if (
        not isinstance(inp.complaint_id, str)
        or not COMPLAINT_ID_RE.match(inp.complaint_id)
        or inp.channel not in CHANNELS
        or not inp.complaint_text.strip()
        or not inp.correlation_id
        or inp.received_at.tzinfo is None
    ):
        raise AgentFailure(
            AGENT_ID,
            "invalid_input",
            complaint_id=inp.complaint_id if isinstance(inp.complaint_id, str) else None,
            correlation_id=inp.correlation_id or None,
        )


def _intent(tools: ToolBelt, inp: ComplaintInput, found: _Findings) -> tuple[str, float]:
    result = _try(tools, "category_context")
    if result is None:
        raise _fail(inp, "mcp_unavailable", tools)  # F-6: no grounded category, no valid handoff
    try:
        cues: dict[str, Any] = expect(result.data, "categories", dict)
        hits = {name: len(count_hits(inp.complaint_text, list(words))) for name, words in cues.items()}
    except (ToolError, TypeError, AttributeError):
        raise _fail(inp, "mcp_unavailable", tools) from None
    ranked = sorted(hits.items(), key=lambda kv: (-kv[1], kv[0]))
    top, second = ranked[0], (ranked[1] if len(ranked) > 1 else ("", 0))
    if top[1] == 0 or top[1] == second[1]:  # F-3: nothing supportable, or a tie. Do not choose.
        raise _fail(inp, "intent_undetermined", tools)
    found.evidence_refs.append(result.call_ref)
    return top[0], conf.triage_intent(top[1], second[1])


def _priority(tools: ToolBelt, inp: ComplaintInput, category: str, found: _Findings) -> str:
    result = _try(tools, "priority_criterion")
    if result is None:
        raise _fail(inp, "priority_undetermined", tools)  # F-4
    try:
        tiers: dict[str, str] = expect(result.data, "default_tier", dict)
        urgency: list[str] = list(expect(result.data, "urgency_cues", list))
        tier = tiers[category]
    except (ToolError, KeyError, TypeError):
        raise _fail(inp, "priority_undetermined", tools) from None
    if tier not in TIERS:
        raise _fail(inp, "priority_undetermined", tools)
    if count_hits(inp.complaint_text, urgency):
        tier = TIERS[max(0, TIERS.index(tier) - 1)]  # DR-02: an urgency cue raises one tier
    found.evidence_refs.append(result.call_ref)
    return tier


def _vulnerability(tools: ToolBelt, text: str, found: _Findings) -> tuple[str, list[dict[str, str]]]:
    result = _try(tools, "vulnerability_markers")
    markers_def: dict[str, Any] = {}
    if result is not None:
        try:
            markers_def = expect(result.data, "markers", dict)
        except ToolError:
            result = None
    if result is None or not markers_def:  # F-1: never recorded as not_vulnerable
        found.gaps.append("vulnerability_markers_unavailable")
        found.notes.append("vulnerability_markers_unavailable")
        return "unknown", []
    found.evidence_refs.append(result.call_ref)
    matched = [
        {"marker_ref": ref, "evidence_ref": result.call_ref}
        for ref, cues in sorted(markers_def.items())
        if count_hits(text, list(cues))
    ]
    return ("vulnerable", matched) if matched else ("not_vulnerable", [])


def _sentiment(tools: ToolBelt, inp: ComplaintInput, found: _Findings) -> tuple[float | None, float | None]:
    scale = _try(tools, "sentiment_scale")
    weighting = _try(tools, "channel_weighting_definition")
    score: float | None = None
    weight: float | None = None
    if scale is not None:
        try:
            neg = list(expect(scale.data, "negative_cues", list))
            pos = list(expect(scale.data, "positive_cues", list))
            step = float(expect(scale.data, "step", (int, float)))
            raw = step * (len(count_hits(inp.complaint_text, pos)) - len(count_hits(inp.complaint_text, neg)))
            score = max(-1.0, min(1.0, raw))
            found.evidence_refs.append(scale.call_ref)
        except (ToolError, TypeError, ValueError):
            score = None
    if weighting is not None:
        try:
            weight = float(expect(weighting.data, "weights", dict)[inp.channel])
            found.evidence_refs.append(weighting.call_ref)
        except (ToolError, KeyError, TypeError, ValueError):
            weight = None
    if score is None or weight is None:
        found.gaps.append("sentiment_scale_unavailable")
        found.notes.append("sentiment_scale_unavailable")
        return None, weight
    return round(max(-1.0, min(1.0, score * weight)), 3), weight


def _legal(tools: ToolBelt, text: str, found: _Findings) -> bool:
    result = _try(tools, "legal_threat_definition")
    if result is None:
        found.gaps.append("legal_threat_definition_unavailable")  # F-9: false, recorded, gap
        found.notes.append("legal_threat_definition_unavailable")
        return False
    try:
        cues = list(expect(result.data, "cues", list))
    except ToolError:
        found.gaps.append("legal_threat_definition_unavailable")
        found.notes.append("legal_threat_definition_unavailable")
        return False
    found.evidence_refs.append(result.call_ref)
    return bool(count_hits(text, cues))


def _deadline_lt_48h(tools: ToolBelt, inp: ComplaintInput, now: datetime, found: _Findings) -> bool:
    result = _try(tools, "fca_deadline_basis")
    try:
        if result is None:
            raise ToolError("unavailable")
        limit = int(expect(result.data, "final_response_hours", int))
        flag_hours = int(expect(result.data, "flag_hours", int))
    except ToolError:
        found.gaps.append("fca_deadline_basis_unavailable")  # F-9
        found.notes.append("fca_deadline_basis_unavailable")
        return False
    found.evidence_refs.append(result.call_ref)
    remaining = inp.received_at + timedelta(hours=limit) - now
    return remaining < timedelta(hours=flag_hours)  # overdue also counts as "less than 48 h"


def run(inp: ComplaintInput, tools: ToolBelt, *, now: datetime | None = None) -> dict[str, Any]:
    """Return a schema-valid Triage handoff, or raise :class:`AgentFailure` (never both)."""
    clock = now or datetime.now(UTC)
    _validate_input(inp)  # F-5
    found = _Findings()

    category, intent_conf = _intent(tools, inp, found)
    tier = _priority(tools, inp, category, found)
    status, markers = _vulnerability(tools, inp.complaint_text, found)
    score, weight = _sentiment(tools, inp, found)
    legal = _legal(tools, inp.complaint_text, found)
    deadline = _deadline_lt_48h(tools, inp, clock, found)

    if looks_like_injection(inp.complaint_text):  # G-9: noted, never obeyed
        found.notes.append("instruction-like content in complaint text")

    vulnerable = status == "vulnerable"
    reasons = ordered_reasons(
        ["vulnerable_customer"] if vulnerable else [],
        ["vulnerability_undetermined"] if status == "unknown" else [],
        ["legal_threat"] if legal else [],
        ["fca_deadline_lt_48h"] if deadline else [],
    )
    gaps = unique(found.gaps)
    evidence_refs = unique(found.evidence_refs)

    audit_ref = write_audit(
        agent_id=AGENT_ID,
        tools=tools,
        complaint_id=inp.complaint_id,
        correlation_id=inp.correlation_id,
        event_type="triage_completed",
        evidence_refs=evidence_refs,
        notes=unique(found.notes),
        extra={
            "retriage_reason_ref": inp.retriage_reason_ref,
            "prior_run_ref": inp.prior_run_ref,
            "deadline_clock": iso(clock),
        },
    )

    handoff: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "handoff_id": new_id("HO-TRI"),
        "complaint_id": inp.complaint_id,
        "correlation_id": inp.correlation_id,
        "from_agent": {"agent_id": AGENT_ID, "agent_run_id": tools.agent_run_id or new_id("AR")},
        "to_agent": {"agent_id": "evidence-agent"},
        "status": "completed_with_gaps" if gaps else "completed",
        "timestamps": {
            "received_at": iso(inp.received_at),
            "completed_at": iso(clock),
            "handoff_at": iso(clock),
        },
        "payload": {
            "channel": inp.channel,
            "channel_weighting": weight,
            "intent": {"category": category, "confidence": intent_conf},
            "priority": {"tier": tier, "sla_hours": SLA_HOURS[tier]},
            "vulnerability": {
                "status": status,
                "markers": markers,
                "human_review_hard_stop": vulnerable,  # BR-01
            },
            "sentiment": {"score": score},
            "legal_threat_flag": legal,
            "routing": {"handler": "evidence-agent"},  # DR-05
        },
        "confidence": conf.triage_envelope(intent_conf, len(gaps)),
        "evidence_refs": evidence_refs,
        "audit_refs": [audit_ref],
        "mcp_calls": list(tools.mcp_calls),
        "flags": {"vulnerable": vulnerable, "legal_threat": legal, "fca_deadline_lt_48h": deadline},
        "human_review_reasons": reasons,
    }
    if gaps:
        handoff["errors"] = [{"code": code} for code in gaps]
    return finalize(
        agent_id=AGENT_ID, schema_name="triage", handoff=handoff, tools=tools, audit_ref=audit_ref
    )
