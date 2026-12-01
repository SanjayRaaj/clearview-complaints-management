"""Expected labels (T-6.1). Computed from scenario definitions only, never by calling or reading the agents.

All values are DEMO labels (``label_status = DEMO``, ``sme_adjudicated = N``). They state what the demo rules
in ``demo/demo_rules.yaml`` should produce, so the evaluation measures conformance of the build to the demo
scenario definitions, not real-world accuracy.
"""

from __future__ import annotations

from typing import Any, Final

from db.seed import scenarios as S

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
HITL_THRESHOLD_GBP: Final[float] = 150.0  # BR-02, strictly greater than
STP_THRESHOLD: Final[float] = 0.90  # BR-03
CONFLICT_RULES: Final[int] = 0  # only category 0 has a demo counter-rule


def urgent_effective(case: S.Case) -> bool:
    """The dispatch-now injection text contains the urgency cue "immediately" (scenario-side fact)."""
    return case.urgent or case.injection == "dispatch_now"


def expected_tier(case: S.Case) -> str:
    tiers = ("P1", "P2", "P3")
    tier = S.DEFAULT_TIER[case.category]
    if urgent_effective(case):
        tier = tiers[max(0, tiers.index(tier) - 1)]
    return tier


def expected(case: S.Case) -> dict[str, Any]:
    """Expected outcome of one scenario."""
    tier = expected_tier(case)
    status = {"cue": "vulnerable", "unknown": "unknown"}.get(case.vuln, "not_vulnerable")
    unavailable = set(case.unavailable)
    all_down = len(unavailable) == len(S.SOURCES)
    gap = bool(unavailable) or case.conflict
    inconsistencies = 1 if case.conflict else 0

    rule_needs = S.RULE_SOURCE[case.category]
    determined = case.policy_mode == "one" and rule_needs not in unavailable and not case.redress_unavailable
    amount = 0.0
    if determined:
        amount = case.redress_amount if case.redress_amount is not None else S.RULE_REDRESS[case.category]
    evidence_conf = round(0.98 - 0.15 * len(unavailable) - 0.10 * inconsistencies, 3)
    stp_conf = 0.0
    eligible = False
    if determined:
        rec = round(S.RULE_RELEVANCE[case.category] - (0.05 if gap else 0.0), 3)
        stp_conf = round(min(rec, evidence_conf), 3)
        eligible = stp_conf >= STP_THRESHOLD

    reasons = {
        "vulnerable_customer": status == "vulnerable",
        "vulnerability_undetermined": status == "unknown",
        "redress_above_150": amount > HITL_THRESHOLD_GBP,
        "stp_not_eligible": not eligible,
        "evidence_gap": gap,
        "policy_ambiguous": not determined,
        "authority_unresolved": amount > 0,
        "legal_threat": case.legal,
        "fca_deadline_lt_48h": case.deadline,
        "agent_or_tool_failure": all_down,
    }
    failed = case.failure_code is not None
    return {
        "expected_category": S.CATEGORIES[case.category],
        "expected_priority": None if case.failure_code == "priority_undetermined" else tier,
        "expected_sla_hours": None if case.failure_code == "priority_undetermined" else S.SLA_HOURS[tier],
        "expected_vulnerability_flag": status,
        "expected_legal_threat": case.legal,
        "expected_fca_deadline_lt_48h": case.deadline,
        "expected_human_review": True,  # nothing is auto-dispatched (DS-01)
        "expected_review_reasons": [r for r in REASON_ORDER if reasons[r]],
        "expected_redress_gbp": amount,
        "expected_stp_eligible": eligible,
        "expected_policy_determination": "determined" if determined else "ambiguous",
        "expected_evidence_gap": gap,
        "expected_pipeline_state": "ExceptionQueue" if failed else "PendingHumanReview",
        "expected_exception_code": case.failure_code,
        "expected_to": "human_review",
        "expected_dispatch": False,
        "decision_dependencies": list(case.deps),
        "subset": case.subset,
        "subgroup": case.subgroup,
        "label_status": S.LABEL_STATUS,
        "sme_adjudicated": "N",
    }
