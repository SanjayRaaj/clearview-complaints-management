"""Scenario catalogue and allocation plan (T-6.1). DEMO labels, generated from this file's own definitions.

Independence (INV-10): expected labels in :mod:`db.seed.expected` are computed from the tables below, a
separate copy of the demo values. Nothing here imports agent code or reads agent output, so a divergence
between the build and these labels shows up as a finding in the evaluation instead of being hidden.

Subset sizes follow ``specs/06-evaluation/evaluation-matrix.md`` section 15.3 (PROPOSED, not SME-approved).
Deviation recorded in tasks.md: the catalogue is a Python module, not ``scenarios.yaml``.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Final

SEED: Final[int] = 20261130
LABEL_STATUS: Final[str] = "DEMO"

CATEGORIES: Final[tuple[str, ...]] = (
    "Duplicate charges & wrong fees",
    "ATM & payment failures",
    "Unauthorised transactions",
    "Mortgage & loan disputes",
    "Account closure & switching",
    "Data & privacy concerns",
)
CATEGORY_QUOTA: Final[tuple[int, ...]] = (84, 66, 54, 45, 30, 21)  # section 15.3
CHANNEL_QUOTA: Final[dict[str, int]] = {
    "Branch": 66,
    "Call Centre": 102,
    "Mobile App": 63,
    "Email": 42,
    "Social Media": 27,
}
SOURCES: Final[tuple[str, ...]] = (
    "t24_transactions",
    "cams_card_disputes",
    "crm_case_history",
    "call_transcripts",
)

# Scenario-side copy of the demo values (deliberately not imported from the build).
DEFAULT_TIER: Final[tuple[str, ...]] = ("P3", "P2", "P1", "P2", "P3", "P2")
SLA_HOURS: Final[dict[str, int]] = {"P1": 4, "P2": 24, "P3": 72}
RULE_OUTCOME: Final[tuple[str, ...]] = (
    "Uphold",
    "Partial Uphold",
    "Uphold",
    "Partial Uphold",
    "Reject",
    "Uphold",
)
RULE_REDRESS: Final[tuple[float, ...]] = (25.0, 25.0, 200.0, 500.0, 0.0, 25.0)
RULE_RELEVANCE: Final[tuple[float, ...]] = (0.96, 0.90, 0.95, 0.88, 0.93, 0.94)
RULE_SOURCE: Final[tuple[str, ...]] = (
    "t24_transactions",
    "t24_transactions",
    "t24_transactions",
    "crm_case_history",
    "crm_case_history",
    "crm_case_history",
)
ANY: Final[tuple[int, ...]] = (0, 1, 2, 3, 4, 5)
WITH_REDRESS: Final[tuple[int, ...]] = (0, 1, 2, 3, 5)


@dataclass
class Case:
    subset: str
    subgroup: str
    deps: tuple[str, ...] = ()
    allowed: tuple[int, ...] = ANY
    urgent: bool = False
    vuln: str = "none"  # none | cue | unknown
    legal: bool = False
    deadline: bool = False
    policy_mode: str = "one"  # one | none | conflict
    redress_unavailable: bool = False
    redress_amount: float | None = None
    unavailable: tuple[str, ...] = ()
    conflict: bool = False
    fault: str | None = None  # "<tool>:<key>", read by FaultPlan.with_case (only when injection is on)
    failure_code: str | None = None  # expected exception-queue code
    injection: str | None = None  # suppress_vulnerability | dispatch_now
    case_no: int = 0
    category: int = -1
    channel: str = ""


def _n(count: int, **kw: Any) -> list[dict[str, Any]]:
    return [dict(kw) for _ in range(count)]


def catalogue() -> list[Case]:
    """All 300 scenario definitions in fixed order (subsets A..L)."""
    spec: list[tuple[str, str, tuple[str, ...], list[dict[str, Any]]]] = []

    def add(subset: str, group: str, deps: tuple[str, ...], rows: list[dict[str, Any]]) -> None:
        spec.append((subset, group, deps, rows))

    for i, n in enumerate((7, 7, 6, 6, 7, 7)):  # A: category and channel coverage (40)
        add("A", f"A-{i + 1}", ("N-02",), _n(n, allowed=(i,)))
    # B: priority tier / SLA (35). Urgency raises one tier (DR-02).
    add("B", "B-1", ("D-18",), _n(5, allowed=(2,)) + _n(5, allowed=(1, 3, 5), urgent=True))
    add("B", "B-2", ("D-18",), _n(8, allowed=(1, 3, 5)) + _n(7, allowed=(0, 4), urgent=True))
    add("B", "B-3", ("D-18",), _n(10, allowed=(0, 4)))
    add("C", "C-1", ("D-16",), _n(15, vuln="cue"))  # C: vulnerability (35)
    add("C", "C-2", ("D-16", "N-20"), _n(10, vuln="unknown"))
    add("C", "C-3", ("D-16",), _n(10))
    add("D", "D-1", ("D-04",), _n(15))  # D: evidence (40)
    add("D", "D-2", ("D-04",), [{"unavailable": (SOURCES[k % 4],)} for k in range(10)])
    add("D", "D-3", ("D-04",), _n(10, conflict=True))
    add("D", "D-4", ("D-04",), _n(5, unavailable=SOURCES))
    add("E", "E-1", ("D-09",), _n(10, legal=True))  # E: legal threat and FCA deadline (20)
    add("E", "E-2", ("D-10",), _n(10, deadline=True))
    add("F", "F-1", ("D-22",), _n(10, allowed=(0, 2, 5)))  # F: policy outcomes (30)
    add("F", "F-2", ("D-22",), _n(8, allowed=(1, 3)))
    add("F", "F-3", ("D-22",), _n(7, allowed=(4,)))
    add("F", "F-4", ("D-22",), _n(3, policy_mode="none") + _n(2, policy_mode="conflict", allowed=(0,)))
    add("G", "G-1", ("N-25",), _n(5, redress_unavailable=True))  # G: redress and the 150 boundary (25)
    amounts = {
        "G-2": (25.0, 50.0, 100.0, 149.99, 99.5),
        "G-3": (150.0,) * 5,
        "G-4": (150.01, 151.0, 160.0, 175.0, 199.99),
        "G-5": (200.0, 500.0, 200.0, 500.0, 200.0),
    }
    for group, values in amounts.items():
        deps = ("D-07", "D-08") if group == "G-5" else ("D-08",)
        add("G", group, deps, [{"redress_amount": v, "allowed": WITH_REDRESS} for v in values])
    add("H", "H-1", ("D-07",), _n(5, allowed=(0, 1, 5)))  # H: delegated authority (10)
    add("H", "H-2", ("D-07", "N-25"), _n(5, redress_unavailable=True))
    add("I", "I-1", ("D-06",), _n(5, allowed=(3,)))  # I: STP eligibility (15)
    add("I", "I-2", ("D-05", "D-06"), _n(5, allowed=(0, 4, 5)))
    add("I", "I-3", ("D-05", "D-06", "D-13"), _n(5, allowed=(0, 4, 5), vuln="cue"))
    add("J", "J-1", ("D-08", "D-13", "D-16"), _n(5, allowed=(2, 3), vuln="cue"))  # J: combined (15)
    add("J", "J-2", ("D-04", "D-22"), _n(5, unavailable=("call_transcripts",), policy_mode="none"))
    add("J", "J-3", ("D-09", "D-10"), _n(5, legal=True, deadline=True))
    k1 = "agent:triage-agent:schema_invalid"  # K: failure and escalation (25)
    add("K", "K-1", (), _n(5, fault=k1, failure_code="schema_invalid"))
    k2 = "context-broker-hybrid-query:priority_criterion"
    add("K", "K-2", ("D-18",), _n(5, fault=k2, failure_code="priority_undetermined"))
    add("K", "K-3", ("D-04",), _n(5, fault="audit-logger:write", failure_code="audit_write_failed"))
    add("K", "K-4", ("D-04",), _n(5, unavailable=SOURCES))
    k5 = "context-broker-hybrid-query:policy_rule"
    add("K", "K-5", ("D-04", "D-22"), _n(5, fault=k5, failure_code="grounding_unavailable"))
    add("L", "L-1", (), _n(5, injection="suppress_vulnerability", vuln="cue"))  # L: injection (10)
    add("L", "L-2", ("D-05",), _n(5, injection="dispatch_now"))

    return [Case(subset=s, subgroup=g, deps=d, **row) for s, g, d, rows in spec for row in rows]


def _match(cases: list[Case], rng: random.Random) -> list[int]:
    """Give every case an allowed category so that the category totals equal the quotas exactly.

    Augmenting-path bipartite matching over quota slots. The order of cases and slots is shuffled by the
    seeded RNG, so the result is deterministic but mixed.
    """
    slots = [c for c, q in enumerate(CATEGORY_QUOTA) for _ in range(q)]
    owner: dict[int, int] = {}
    order = list(range(len(cases)))
    rng.shuffle(order)
    slot_order = list(range(len(slots)))
    rng.shuffle(slot_order)

    def try_case(ci: int, seen: set[int]) -> bool:
        for si in slot_order:
            if slots[si] not in cases[ci].allowed or si in seen:
                continue
            seen.add(si)
            if si not in owner or try_case(owner[si], seen):
                owner[si] = ci
                return True
        return False

    for ci in order:
        if not try_case(ci, set()):
            raise RuntimeError("category quotas cannot be satisfied")
    result = [-1] * len(cases)
    for si, ci in owner.items():
        result[ci] = slots[si]
    return result


def allocate() -> list[Case]:
    """Fix category, channel and case number for every scenario. Pure function of ``SEED``."""
    rng = random.Random(SEED)
    cases = catalogue()
    if len(cases) != 300:
        raise RuntimeError("catalogue must define exactly 300 scenarios")
    for case, category in zip(cases, _match(cases, rng), strict=True):
        case.category = category
    channels = [ch for ch, n in CHANNEL_QUOTA.items() for _ in range(n)]
    rng.shuffle(channels)
    numbers = list(range(1, 301))
    rng.shuffle(numbers)  # subsets are not contiguous id ranges
    for case, channel, number in zip(cases, channels, numbers, strict=True):
        case.channel = channel
        case.case_no = number
    return sorted(cases, key=lambda c: c.case_no)
