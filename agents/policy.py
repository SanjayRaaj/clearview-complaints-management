"""Policy Agent (ATS12-ATS16). DEMO: applies mock DEMO-RULE-nnn references retrieved via hybrid query.

Behaviour follows specs/04-prompt-contracts/policy.prompt.md. Rules exist only if a query returned them.
Redress comes only from a retrieved redress rule. ``band`` and ``required_authority`` stay ``null`` (DR-08):
the £150 review trigger, the £25/£200/£500 scale and the £50/£250/£1,000 authority limits are separate
controls and are never derived from each other.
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
    new_id,
    ordered_reasons,
    unique,
    write_audit,
)
from backend.app.tools import HITL_THRESHOLD_GBP, ToolBelt, ToolError

AGENT_ID: Final[str] = "policy-agent"
OUTCOMES: Final[tuple[str, ...]] = ("Uphold", "Partial Uphold", "Reject")


def _fail(evd: dict[str, Any], code: str, tools: ToolBelt | None = None) -> AgentFailure:
    audit_ref: str | None = None
    if tools is not None and code != "audit_write_failed":
        try:
            audit_ref = tools.audit(event_type="agent_failure", evidence_refs=[], notes=[f"failure:{code}"])
        except ToolError:
            audit_ref = None
    return AgentFailure(
        AGENT_ID,
        code,
        complaint_id=evd.get("complaint_id"),
        correlation_id=evd.get("correlation_id"),
        audit_ref=audit_ref,
    )


def _consistent(evd: dict[str, Any]) -> bool:
    """F-9: carried values must agree with the flags. Nothing is repaired."""
    ctx, flags = evd["payload"]["triage_context"], evd["flags"]
    reasons = evd["human_review_reasons"]
    if (ctx["vulnerability_status"] == "vulnerable") != flags["vulnerable"]:
        return False
    if ctx["legal_threat_flag"] != flags["legal_threat"]:
        return False
    if ctx["vulnerability_status"] == "unknown" and "vulnerability_undetermined" not in reasons:
        return False
    return not (evd["payload"]["evidence_gap"] and "evidence_gap" not in reasons)


def _rules(data: dict[str, Any]) -> list[dict[str, Any]]:
    rules = data.get("rules")
    if not isinstance(rules, list):
        raise ToolError("invalid_response")
    out = [r for r in rules if isinstance(r, dict) and isinstance(r.get("rule_ref"), str) and r["rule_ref"]]
    if len(out) != len(rules):
        raise ToolError("invalid_response")
    return out


def run(
    evidence: dict[str, Any],
    tools: ToolBelt,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return a schema-valid Policy handoff, or raise :class:`AgentFailure`."""
    clock = now or datetime.now(UTC)
    check_upstream(agent_id=AGENT_ID, schema_name="evidence", document=evidence, expected_to=AGENT_ID)  # F-1
    if not _consistent(evidence):
        raise _fail(evidence, "inconsistent_input", tools)  # F-9

    complaint_id: str = evidence["complaint_id"]
    correlation_id: str = evidence["correlation_id"]
    pay = evidence["payload"]
    package = pay["evidence_package"]
    gap: bool = pay["evidence_gap"]

    # ATS12: the only source of rules is the hybrid query result (BR-15).
    try:
        rule_result = tools.hybrid_query("policy_rule")
        rules = _rules(rule_result.data)
    except ToolError:
        raise _fail(evidence, "grounding_unavailable", tools) from None  # F-2

    own_refs = [rule_result.call_ref]
    notes: list[str] = []
    errors: list[dict[str, str]] = []
    outcomes = {r.get("outcome_hint") for r in rules}

    determination = "ambiguous"
    outcome: str | None = None
    citations = [{"rule_ref": r["rule_ref"], "source_ref": rule_result.call_ref} for r in rules]
    competing: list[dict[str, str]] = []
    amount = 0.0
    rec_conf = conf.AMBIGUOUS_NO_RULE
    reasoning: str
    liability: str

    if not rules:  # F-3
        citations = []
        reasoning = (
            f"No applicable rule was returned by query {rule_result.call_ref}; no outcome is recommended. "
            "Redress amount 0 is a schema placeholder, not a decision."
        )
        liability = f"No liability assessment: no rule retrieved ({rule_result.call_ref})."
    elif len(rules) > 1 and (len(outcomes) > 1 or any(o not in OUTCOMES for o in outcomes)):  # F-4
        competing, citations = citations, []
        rec_conf = conf.AMBIGUOUS_CONFLICT
        reasoning = (
            f"Retrieved rules conflict ({', '.join(r['rule_ref'] for r in rules)}); neither is preferred. "
            "Redress amount 0 is a schema placeholder, not a decision."
        )
        liability = f"No liability assessment: conflicting rules ({rule_result.call_ref})."
    elif len(rules) > 1:
        # Two rules, same outcome: still treated as ambiguous because the demo defines 1 rule => determined.
        competing, citations = citations, []
        rec_conf = conf.AMBIGUOUS_CONFLICT
        reasoning = "More than one rule applies; the demo requires exactly one (DR-09)."
        liability = f"No liability assessment: multiple rules ({rule_result.call_ref})."
    else:
        rule = rules[0]
        needed = [s for s in rule.get("required_sources", []) if s in package]
        not_usable = [s for s in needed if package[s]["status"] != "retrieved"]
        if not_usable:  # evidence too incomplete for the rule to be applied
            citations = []
            competing = []
            rec_conf = conf.AMBIGUOUS_EVIDENCE
            reasoning = (
                f"Rule {rule['rule_ref']} needs evidence from {', '.join(not_usable)}, which is not "
                "retrieved; no outcome is recommended. Redress amount 0 is a schema placeholder."
            )
            liability = f"No liability assessment: required evidence missing ({rule_result.call_ref})."
        else:
            amount_ref: str | None = None
            try:
                redress = tools.hybrid_query("redress_rule", {"rule_ref": rule["rule_ref"]})
                own_refs.append(redress.call_ref)
                raw = redress.data.get("amount_gbp")
                if isinstance(raw, bool) or not isinstance(raw, (int, float)) or raw < 0:
                    raise ToolError("invalid_response")
                amount = round(float(raw), 2)
                amount_ref = redress.call_ref
            except ToolError:
                amount_ref = None
            if amount_ref is None:  # F-5
                citations = []
                amount = 0.0
                rec_conf = conf.AMBIGUOUS_NO_RULE
                errors.append({"code": "redress_not_determined"})
                reasoning = (
                    f"No redress rule could be retrieved for {rule['rule_ref']}. Amount 0 is a schema "
                    "placeholder and is not a 'no redress' decision."
                )
                liability = f"No liability assessment: redress undetermined ({rule_result.call_ref})."
            else:
                determination = "determined"
                outcome = str(rule["outcome_hint"])
                relevance = float(rule.get("relevance", 0.0))
                rec_conf = conf.policy_recommendation(relevance, gap)
                links = ", ".join(unique(evidence["evidence_refs"])[:6]) or "none"
                reasoning = (
                    f"Rule {rule['rule_ref']} (query {rule_result.call_ref}) applied to evidence "
                    f"references [{links}]; redress from {amount_ref}."
                )
                if gap:
                    reasoning += " An upstream evidence gap is carried forward."
                liability = (
                    f"Per {rule['rule_ref']} (query {rule_result.call_ref}); for reviewer confirmation."
                )

    if determination == "ambiguous" and not citations and not competing:
        competing = []
    # Precedents and SOP are optional; a failure here is a recorded gap, not a failure (ATS16).
    precedents: list[dict[str, str]] = []
    try:
        prec = tools.hybrid_query("precedent")
        own_refs.append(prec.call_ref)
        precedents = [
            {"ref": p["ref"], "relevance_note": "demo precedent"}
            for p in prec.data.get("precedents", [])
            if isinstance(p, dict) and isinstance(p.get("ref"), str) and p["ref"]
        ]
    except ToolError:
        notes.append("precedent_unavailable")
    sop: dict[str, Any] = {"performed": False, "ref": None}
    try:
        sop_result = tools.hybrid_query("sop")
        own_refs.append(sop_result.call_ref)
        sop_ref = sop_result.data.get("sop_ref")
        if isinstance(sop_ref, str) and sop_ref:
            sop = {"performed": True, "ref": sop_ref, "result_note": "demo SOP cross-check against rule"}
    except ToolError:
        notes.append("sop_unavailable")
    if not sop["performed"]:
        reasoning += " SOP cross-check was not performed (not retrieved)."

    exceeds = amount > HITL_THRESHOLD_GBP  # BR-02: exactly 150 is False
    reasons = ordered_reasons(
        evidence["human_review_reasons"],  # INV-02: nothing removed
        ["redress_above_150"] if exceeds else [],
        ["policy_ambiguous"] if determination == "ambiguous" else [],
        ["evidence_gap"] if gap else [],
        ["authority_unresolved"] if amount > 0 else [],  # DR-08: authority is never determined
    )
    envelope_conf = conf.policy_envelope(rec_conf, evidence["confidence"])
    evidence_refs = unique([*evidence["evidence_refs"], *own_refs])

    audit_ref = write_audit(
        agent_id=AGENT_ID,
        tools=tools,
        complaint_id=complaint_id,
        correlation_id=correlation_id,
        event_type="policy_completed",
        evidence_refs=evidence_refs,
        notes=unique(notes),
        extra={"determination": determination},
    )

    recommendation: dict[str, Any] = {
        "determination": determination,
        "outcome": outcome,
        "confidence": rec_conf,
        "fca_disp_citations": citations if determination == "determined" else [],
        "liability": {"summary": liability},
        "reasoning_summary": reasoning,
    }
    if determination == "ambiguous" and competing:
        recommendation["competing_citations"] = competing

    handoff: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "handoff_id": new_id("HO-POL"),
        "complaint_id": complaint_id,
        "correlation_id": correlation_id,
        "from_agent": {"agent_id": AGENT_ID, "agent_run_id": tools.agent_run_id or new_id("AR")},
        "to_agent": {"agent_id": "draft-agent"},
        "status": (
            "completed_with_gaps" if gap or determination == "ambiguous" or amount > 0 else "completed"
        ),
        "timestamps": {
            "received_at": evidence["timestamps"]["received_at"],
            "completed_at": iso(clock),
            "handoff_at": iso(clock),
        },
        "payload": {
            "recommendation": recommendation,
            "redress": {
                "amount_gbp": amount,
                "band": None,  # DR-08
                "exceeds_hitl_threshold": exceeds,
                "required_authority": None,  # DR-08
            },
            "precedents": precedents,
            "sop_crosscheck": sop,
            "carry_forward": {
                "vulnerability_status": pay["triage_context"]["vulnerability_status"],
                "legal_threat_flag": pay["triage_context"]["legal_threat_flag"],
                "evidence_gap": gap,
            },
        },
        "confidence": envelope_conf,
        "evidence_refs": evidence_refs,
        "audit_refs": unique([*evidence["audit_refs"], audit_ref]),
        "mcp_calls": list(tools.mcp_calls),
        "flags": dict(evidence["flags"]),
        "human_review_reasons": reasons,
    }
    if errors:
        handoff["errors"] = errors
    return finalize(
        agent_id=AGENT_ID, schema_name="policy", handoff=handoff, tools=tools, audit_ref=audit_ref
    )
