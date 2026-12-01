"""Draft Agent (ATS17-ATS22). DEMO: STP check, hard-stop mirror, neutral draft letter, human-review handoff.

Behaviour follows specs/04-prompt-contracts/draft.prompt.md. ``to`` is always ``human_review``: automatic
dispatch is disabled (D-05 / DS-01). This agent never calls ``notification-service`` and cannot: it is not on
its tool allow-list. The letter states no outcome, redress, amount, date or deadline (G-5, G-7).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Final

from agents import confidence as conf
from agents.common import (
    SCHEMA_VERSION,
    AgentFailure,
    check_upstream,
    finalize,
    iso,
    looks_like_injection,
    new_id,
    ordered_reasons,
    unique,
    write_audit,
)
from backend.app.demo_knowledge import HITL_THRESHOLD_GBP
from backend.app.tools import LetterStorageError, LetterStore, ToolBelt, ToolError

AGENT_ID: Final[str] = "draft-agent"
TONE: Final[str] = "empathic, legally precise, non-defensive"  # BR-11
PATHWAYS: Final[tuple[str, str, str]] = (
    "Approve & Dispatch",
    "Request Agent Re-triage",
    "Escalate to Investigations",
)

# Neutral letter text: acknowledges receipt and review only. No outcome, amount, date or rule text.
LETTER_BODY: Final[str] = (
    "Dear Customer,\n\n"
    "Thank you for getting in touch with us about your complaint. We are sorry that you have needed to "
    "raise this with us, and we want to make sure it is looked at properly.\n\n"
    "A member of our team is reviewing the details you gave us together with our records. We will write "
    "to you again once that review is complete.\n\n"
    "If anything you have told us has changed, or you would like to add to it, please let us know.\n\n"
    "Yours sincerely,\nComplaints Team\n\n"
    "[DEMO DRAFT - for reviewer editing; not sent]"
)


def _fail(pol: dict[str, Any], code: str, tools: ToolBelt | None = None) -> AgentFailure:
    audit_ref: str | None = None
    if tools is not None and code != "audit_write_failed":
        try:
            audit_ref = tools.audit(event_type="agent_failure", evidence_refs=[], notes=[f"failure:{code}"])
        except ToolError:
            audit_ref = None
    return AgentFailure(
        AGENT_ID,
        code,
        complaint_id=pol.get("complaint_id"),
        correlation_id=pol.get("correlation_id"),
        audit_ref=audit_ref,
    )


def _consistent(pol: dict[str, Any]) -> bool:
    """TASK 2: no repair. Any contradiction between carried values is F-2."""
    pay, flags, reasons = pol["payload"], pol["flags"], pol["human_review_reasons"]
    red, cf, rec = pay["redress"], pay["carry_forward"], pay["recommendation"]
    if red["exceeds_hitl_threshold"] != (red["amount_gbp"] > HITL_THRESHOLD_GBP):
        return False
    if (cf["vulnerability_status"] == "vulnerable") != flags["vulnerable"]:
        return False
    if cf["legal_threat_flag"] != flags["legal_threat"]:
        return False
    if cf["evidence_gap"] and "evidence_gap" not in reasons:
        return False
    return not (rec["determination"] == "ambiguous" and "policy_ambiguous" not in reasons)


def run(
    policy: dict[str, Any],
    tools: ToolBelt,
    letters: LetterStore,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return a schema-valid Draft handoff addressed to human review, or raise :class:`AgentFailure`."""
    clock = now or datetime.now(UTC)
    check_upstream(agent_id=AGENT_ID, schema_name="policy", document=policy, expected_to=AGENT_ID)  # F-1
    if not _consistent(policy):
        raise _fail(policy, "inconsistent_input", tools)  # F-2

    complaint_id: str = policy["complaint_id"]
    correlation_id: str = policy["correlation_id"]
    pay = policy["payload"]
    flags = dict(policy["flags"])
    rec, red = pay["recommendation"], pay["redress"]
    determined = rec["determination"] == "determined"
    notes: list[str] = ["stp_confidence_rule_provisional_D-05_D-06", "awaiting_reviewer_approval"]

    # STP (ATS17): provisional min() rule from draft.prompt.md TASK 5.
    stp_conf = conf.stp_confidence(policy["confidence"], rec["confidence"])
    eligible = conf.stp_eligible(stp_conf, determined)

    amount = float(red["amount_gbp"])
    hard_stops = {
        "vulnerable_customer": bool(flags["vulnerable"]),  # BR-01; unknown is NOT set here
        "redress_above_150": amount > HITL_THRESHOLD_GBP,  # BR-02
        "legal_threat": bool(flags["legal_threat"]),
        "fca_deadline_under_48h": bool(flags["fca_deadline_lt_48h"]),
    }
    reasons = ordered_reasons(
        policy["human_review_reasons"],  # INV-02
        ["stp_not_eligible"] if not eligible else [],
    )
    if any(c.get("code") == "redress_not_determined" for c in policy.get("errors", [])):
        notes.append("redress_placeholder_zero_N-25")
    if looks_like_injection(rec["reasoning_summary"]):
        notes.append("instruction-like content in upstream field")  # G-10

    # Brand voice is optional (F-7): failure is recorded, never fatal.
    grounding: list[str] = []
    own_refs: list[str] = []
    try:
        voice = tools.hybrid_query("brand_voice")
        own_refs.append(voice.call_ref)
        ref = voice.data.get("voice_ref")
        if isinstance(ref, str) and ref:
            grounding.append(ref)
    except ToolError:
        notes.append("brand_voice_unavailable")

    try:
        draft_ref = letters.store(complaint_id=complaint_id, run_id=None, body=LETTER_BODY)
    except LetterStorageError:
        raise _fail(policy, "letter_storage_unavailable", tools) from None  # F-8
    if tools.fault("letter_storage"):
        raise _fail(policy, "letter_storage_unavailable", tools)

    evidence_refs = unique([*policy["evidence_refs"], *own_refs])
    audit_ref = write_audit(
        agent_id=AGENT_ID,
        tools=tools,
        complaint_id=complaint_id,
        correlation_id=correlation_id,
        event_type="draft_completed",
        evidence_refs=evidence_refs,
        notes=unique(notes),
        extra={"draft_ref": draft_ref, "stp_eligible": eligible},
    )

    errors = [
        {"code": c["code"]} for c in policy.get("errors", []) if c.get("code") == "redress_not_determined"
    ]
    clean = not reasons and not errors and bool(grounding)
    handoff: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "handoff_id": new_id("HO-DRF"),
        "complaint_id": complaint_id,
        "correlation_id": correlation_id,
        "from_agent": {"agent_id": AGENT_ID, "agent_run_id": tools.agent_run_id or new_id("AR")},
        "to": "human_review",  # G-1: always, while auto-dispatch is disabled
        "status": "completed" if clean else "completed_with_gaps",
        "timestamps": {
            "received_at": policy["timestamps"]["received_at"],
            "completed_at": iso(clock),
            "handoff_at": iso(clock),
        },
        "payload": {
            "stp": {"eligible": eligible, "confidence": stp_conf, "threshold": 0.9},
            "letter": {"draft_ref": draft_ref, "tone": TONE, "grounding_refs": grounding},
            "redress_package": {
                "amount_gbp": amount,
                "band": red["band"],
                "required_authority": red["required_authority"],
                "analyst_override": {"applied": False},
            },
            "hard_stops": hard_stops,
            "human_review_required": True,
            "decision_pathways_available": list(PATHWAYS),
            "dispatch": {"status": "not_dispatched"},
        },
        "confidence": stp_conf,
        "evidence_refs": evidence_refs,
        "audit_refs": unique([*policy["audit_refs"], audit_ref]),
        "mcp_calls": list(tools.mcp_calls),
        "flags": flags,
        "human_review_reasons": reasons,
    }
    if errors:
        handoff["errors"] = errors
    return finalize(agent_id=AGENT_ID, schema_name="draft", handoff=handoff, tools=tools, audit_ref=audit_ref)
