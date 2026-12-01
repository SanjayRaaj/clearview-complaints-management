"""Policy agent tests (policy.prompt.md TASK + F-1..F-11). BR-02 boundary and DR-08 are pinned here."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from agents import evidence, policy, triage
from agents.common import AgentFailure
from backend.app.contracts import validate
from backend.app.demo_knowledge import CATEGORIES
from tests.agents.rig import NOW, Rig, reasons

TEXT = {
    CATEGORIES[0]: "I was charged twice for the same fee.",
    CATEGORIES[1]: "The ATM kept my card.",
    CATEGORIES[2]: "I did not authorise this payment, it is fraud.",
    CATEGORIES[3]: "I have a question about my mortgage repayment.",
    CATEGORIES[4]: "I want to close my account and switch bank.",
    CATEGORIES[5]: "You shared my information. This is a privacy matter.",
}


def _evidence(rig: Rig, text: str) -> dict[str, Any]:
    t = triage.run(rig.complaint(text), rig.belt("triage-agent"), now=NOW)
    rig.category[rig.correlation_id] = t["payload"]["intent"]["category"]
    return evidence.run(t, rig.belt("evidence-agent"), now=NOW)


def _policy(rig: Rig, text: str = TEXT[CATEGORIES[0]]) -> dict[str, Any]:
    return policy.run(_evidence(rig, text), rig.belt("policy-agent"), now=NOW)


def _failure(rig: Rig, evd: dict[str, Any]) -> AgentFailure:
    with pytest.raises(AgentFailure) as info:
        policy.run(evd, rig.belt("policy-agent"), now=NOW)
    return info.value


def test_determined_with_citation_grounded_in_a_hybrid_call() -> None:
    rig = Rig()
    out = _policy(rig)
    rec = out["payload"]["recommendation"]
    assert validate("policy", out) == []
    assert rec["determination"] == "determined"
    assert rec["outcome"] == "Uphold"
    hybrid_refs = {c["call_ref"] for c in out["mcp_calls"] if c["tool"] == "context-broker-hybrid-query"}
    assert rec["fca_disp_citations"], "citation required when determined"
    assert all(c["source_ref"] in hybrid_refs for c in rec["fca_disp_citations"])  # INV-08
    assert rec["fca_disp_citations"][0]["rule_ref"].startswith("DEMO-RULE-")


@pytest.mark.parametrize(
    ("category", "amount", "exceeds"),
    [
        (CATEGORIES[0], 25.0, False),
        (CATEGORIES[1], 25.0, False),
        (CATEGORIES[2], 200.0, True),
        (CATEGORIES[3], 500.0, True),
        (CATEGORIES[4], 0.0, False),
        (CATEGORIES[5], 25.0, False),
    ],
)
def test_redress_comes_from_the_rule_and_br02_flag_matches(
    category: str, amount: float, exceeds: bool
) -> None:
    out = _policy(Rig(), TEXT[category])
    assert out["payload"]["redress"]["amount_gbp"] == amount
    assert out["payload"]["redress"]["exceeds_hitl_threshold"] is exceeds
    assert ("redress_above_150" in reasons(out)) is exceeds


@pytest.mark.parametrize(
    ("amount", "exceeds"),
    [(0.0, False), (149.99, False), (150.0, False), (150.01, True), (151.0, True), (500.0, True)],
)
def test_br02_boundary_exactly_150_is_not_above(amount: float, exceeds: bool) -> None:
    rig = Rig(redress_override=amount)
    out = _policy(rig)
    assert out["payload"]["redress"]["exceeds_hitl_threshold"] is exceeds
    assert ("redress_above_150" in reasons(out)) is exceeds
    assert validate("policy", out) == []


@pytest.mark.parametrize("category", CATEGORIES)
def test_dr08_band_and_authority_are_always_null(category: str) -> None:
    redress = _policy(Rig(), TEXT[category])["payload"]["redress"]
    assert redress["band"] is None
    assert redress["required_authority"] is None


def test_authority_unresolved_added_whenever_amount_positive() -> None:
    assert "authority_unresolved" in reasons(_policy(Rig(), TEXT[CATEGORIES[0]]))  # 25
    assert "authority_unresolved" not in reasons(_policy(Rig(), TEXT[CATEGORIES[4]]))  # 0


def test_150_and_authority_limits_are_not_conflated() -> None:
    # 200 is above 150 (review) but redress at 200 does not map to a Lead/Manager authority.
    out = _policy(Rig(), TEXT[CATEGORIES[2]])
    assert out["payload"]["redress"]["exceeds_hitl_threshold"] is True
    assert out["payload"]["redress"]["required_authority"] is None


def test_f3_no_rule_is_ambiguous_with_no_outcome() -> None:
    out = _policy(Rig(controls={"policy_rules": "none"}))
    rec = out["payload"]["recommendation"]
    assert rec["determination"] == "ambiguous"
    assert rec["outcome"] is None
    assert rec["fca_disp_citations"] == []
    assert "policy_ambiguous" in reasons(out)
    assert out["payload"]["redress"]["amount_gbp"] == 0
    assert "placeholder" in rec["reasoning_summary"]
    assert validate("policy", out) == []


def test_f4_conflicting_rules_populate_competing_citations() -> None:
    out = _policy(Rig(controls={"policy_rules": "conflict"}))
    rec = out["payload"]["recommendation"]
    assert rec["determination"] == "ambiguous"
    assert rec["outcome"] is None
    assert {c["rule_ref"] for c in rec["competing_citations"]} == {"DEMO-RULE-101", "DEMO-RULE-901"}
    assert "policy_ambiguous" in reasons(out)


def test_f5_redress_rule_unavailable() -> None:
    out = _policy(Rig(controls={"redress_rule": "unavailable"}))
    rec = out["payload"]["recommendation"]
    assert rec["determination"] == "ambiguous"
    assert out["errors"] == [{"code": "redress_not_determined"}]
    assert out["payload"]["redress"]["amount_gbp"] == 0
    assert "placeholder" in rec["reasoning_summary"]


def test_missing_required_evidence_is_ambiguous_and_names_the_source() -> None:
    rig = Rig(unavailable={"t24_transactions"})
    out = _policy(rig)
    rec = out["payload"]["recommendation"]
    assert rec["determination"] == "ambiguous"
    assert "t24_transactions" in rec["reasoning_summary"]
    assert {"evidence_gap", "policy_ambiguous"} <= reasons(out)


def test_unrelated_evidence_gap_does_not_force_ambiguous() -> None:
    rig = Rig(unavailable={"call_transcripts"})  # DEMO-RULE-101 only needs T24
    out = _policy(rig)
    assert out["payload"]["recommendation"]["determination"] == "determined"
    assert "evidence_gap" in reasons(out)
    assert out["payload"]["carry_forward"]["evidence_gap"] is True
    assert out["status"] == "completed_with_gaps"


def test_flags_and_upstream_reasons_are_carried_unchanged() -> None:
    rig = Rig()
    evd = _evidence(rig, "My husband recently died. I was charged twice. I will see my solicitor.")
    out = policy.run(evd, rig.belt("policy-agent"), now=NOW)
    assert out["flags"] == evd["flags"]
    assert set(evd["human_review_reasons"]) <= reasons(out)
    assert out["payload"]["carry_forward"]["vulnerability_status"] == "vulnerable"
    assert out["payload"]["carry_forward"]["legal_threat_flag"] is True


def test_unknown_vulnerability_is_carried_never_downgraded() -> None:
    rig = Rig(controls={"marker_list": "unavailable"})
    out = _policy(rig)
    assert out["payload"]["carry_forward"]["vulnerability_status"] == "unknown"
    assert "vulnerability_undetermined" in reasons(out)


def test_policy_agent_cannot_use_secure_query_executor() -> None:
    from backend.app.tools import ToolNotPermittedError

    with pytest.raises(ToolNotPermittedError):
        Rig().belt("policy-agent").query_source("t24_transactions")


def test_f9_inconsistent_vulnerable_flag_is_not_repaired() -> None:
    rig = Rig()
    evd = _evidence(rig, "My husband recently died. I was charged twice.")
    bad = copy.deepcopy(evd)
    bad["flags"]["vulnerable"] = False
    assert _failure(rig, bad).code == "inconsistent_input"


def test_f9_legal_threat_flag_contradicting_triage_context_is_not_repaired() -> None:
    rig = Rig()
    bad = copy.deepcopy(_evidence(rig, "I was charged twice. I will see my solicitor."))
    bad["flags"]["legal_threat"] = False
    bad["human_review_reasons"].remove("legal_threat")  # keep the schema-level rule satisfied
    assert _failure(rig, bad).code == "inconsistent_input"


def test_gap_without_reason_is_rejected_by_the_evidence_schema_first() -> None:
    rig = Rig(unavailable={"call_transcripts"})
    bad = copy.deepcopy(_evidence(rig, TEXT[CATEGORIES[0]]))
    bad["human_review_reasons"].remove("evidence_gap")
    assert _failure(rig, bad).code == "invalid_input"  # F-1 fires before the F-9 consistency check


def test_f1_invalid_input_retrieves_nothing() -> None:
    rig = Rig()
    evd = _evidence(rig, TEXT[CATEGORIES[0]])
    del evd["payload"]
    before = len(rig.calls.rows)
    assert _failure(rig, evd).code == "invalid_input"
    assert len(rig.calls.rows) == before


def test_f2_grounding_unavailable() -> None:
    rig = Rig()
    evd = _evidence(rig, TEXT[CATEGORIES[0]])
    rig.faults.enabled = True
    rig.faults.faults[("context-broker-hybrid-query", "policy_rule")] = "always"
    assert _failure(rig, evd).code == "grounding_unavailable"


def test_f10_audit_failure_means_no_handoff() -> None:
    rig = Rig()
    evd = _evidence(rig, TEXT[CATEGORIES[0]])
    rig.audit.fail = True
    assert _failure(rig, evd).code == "audit_write_failed"


def test_f11_schema_invalid_fault() -> None:
    rig = Rig()
    evd = _evidence(rig, TEXT[CATEGORIES[0]])
    rig.faults.enabled = True
    rig.faults.faults[("agent", "policy-agent:schema_invalid")] = "always"
    assert _failure(rig, evd).code == "schema_invalid"
