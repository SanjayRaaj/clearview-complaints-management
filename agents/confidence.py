"""DEMO confidence formulas (DR-10). Provisional 0-1 scale (U-6); never presented as calibrated.

Every formula is a plain, inspectable rule over mock inputs so that tests can pin each boundary.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

STP_THRESHOLD: Final[float] = 0.90  # BR-03 (CONFIRMED): STP needs confidence >= 90 %.

AMBIGUOUS_CONFLICT: Final[float] = 0.30  # two retrieved rules disagree
AMBIGUOUS_NO_RULE: Final[float] = 0.20  # nothing retrieved
AMBIGUOUS_EVIDENCE: Final[float] = 0.25  # rule found but its required evidence is missing


def clamp(value: float) -> float:
    return round(min(1.0, max(0.0, value)), 3)


def triage_intent(top_hits: int, second_hits: int) -> float:
    """More distinct cue matches for the winning category raise it; a close runner-up lowers it."""
    return clamp(0.75 + 0.08 * min(top_hits, 3) - 0.05 * second_hits)


def triage_envelope(intent_confidence: float, gap_count: int) -> float:
    """Each value that could only be produced as null/unknown lowers the envelope by 0.05."""
    return clamp(intent_confidence - 0.05 * gap_count)


def evidence(statuses: Sequence[str], inconsistencies: int) -> float:
    unavailable = sum(1 for s in statuses if s == "unavailable")
    empty = sum(1 for s in statuses if s == "empty")
    return clamp(0.98 - 0.15 * unavailable - 0.03 * empty - 0.10 * inconsistencies)


def policy_recommendation(relevance: float, evidence_gap: bool) -> float:
    return clamp(relevance - (0.05 if evidence_gap else 0.0))


def policy_envelope(recommendation: float, evidence_confidence: float) -> float:
    return clamp(min(recommendation, evidence_confidence))


def stp_confidence(envelope: float, recommendation: float) -> float:
    """draft.prompt.md TASK 5: the lower of the two upstream values (provisional, D-05/D-06)."""
    return clamp(min(envelope, recommendation))


def stp_eligible(confidence: float, determined: bool) -> bool:
    """BR-03: >= 0.90 and a determined recommendation. 0.90 is eligible, 0.899 is not."""
    return determined and confidence >= STP_THRESHOLD
