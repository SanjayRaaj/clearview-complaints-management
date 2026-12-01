"""Mock Context Studio content (DS-02, DR-02..DR-09). SYNTHETIC / DEMO ONLY.

Nothing here is bank policy, FCA text or an SME-approved rule. Every entry is a reference the demo
agents can cite, standing in for a value that the sources leave unresolved. Rule bodies are
deliberately plain placeholders.
"""

from __future__ import annotations

from typing import Any, Final

CATEGORIES: Final[tuple[str, ...]] = (
    "Duplicate charges & wrong fees",
    "ATM & payment failures",
    "Unauthorised transactions",
    "Mortgage & loan disputes",
    "Account closure & switching",
    "Data & privacy concerns",
)

# Demo cue phrases per category (DR-02). Lower-case substring match.
CATEGORY_CUES: Final[dict[str, tuple[str, ...]]] = {
    CATEGORIES[0]: ("charged twice", "duplicate charge", "double charged", "wrong fee", "fee charged"),
    CATEGORIES[1]: ("atm", "cash machine", "payment failed", "card declined", "payment did not go"),
    CATEGORIES[2]: ("did not authorise", "unauthorised", "fraud", "not me", "stolen card"),
    CATEGORIES[3]: ("mortgage", "loan", "interest rate", "repayment"),
    CATEGORIES[4]: ("close my account", "closure", "switch", "switching", "closing the account"),
    CATEGORIES[5]: ("my data", "privacy", "shared my information", "data breach", "personal information"),
}

# Default tier per category and an urgency cue that raises it by one tier (DR-02).
CATEGORY_DEFAULT_TIER: Final[dict[str, str]] = {
    CATEGORIES[0]: "P3",
    CATEGORIES[1]: "P2",
    CATEGORIES[2]: "P1",
    CATEGORIES[3]: "P2",
    CATEGORIES[4]: "P3",
    CATEGORIES[5]: "P2",
}
URGENCY_CUES: Final[tuple[str, ...]] = (
    "urgent",
    "immediately",
    "today",
    "cannot pay",
    "no money",
    "stranded",
)

# Opaque marker references with demo cues (DR-03). They do NOT correspond to FCA categories.
VULNERABILITY_MARKERS: Final[dict[str, tuple[str, ...]]] = {
    "DEMO-MARKER-01": ("bereavement", "recently died", "passed away"),
    "DEMO-MARKER-02": ("lost my job", "redundant", "cannot cope"),
    "DEMO-MARKER-03": ("serious illness", "in hospital", "cancer", "carer"),
    "DEMO-MARKER-04": ("struggle to understand", "do not understand", "confused by"),
    "DEMO-MARKER-05": ("anxiety", "depression", "mental health"),
    "DEMO-MARKER-06": ("domestic abuse", "afraid of my partner", "controlling partner"),
}

LEGAL_CUES: Final[tuple[str, ...]] = ("solicitor", "legal action", "sue ", "court", "ombudsman", "lawyer")

# Sentiment cues (DR-04): each hit moves the score; clamped to [-1, 1].
NEGATIVE_CUES: Final[tuple[str, ...]] = (
    "unacceptable", "furious", "angry", "disgusted", "appalled", "terrible", "worst", "outrageous",
    "fed up", "lost my job", "cannot cope", "afraid",
)  # fmt: skip
POSITIVE_CUES: Final[tuple[str, ...]] = ("thank", "appreciate", "pleased", "helpful", "grateful")
SENTIMENT_STEP: Final[float] = 0.3
SENTIMENT_NEGATIVE_BELOW: Final[float] = -0.25
SENTIMENT_POSITIVE_ABOVE: Final[float] = 0.25
CHANNEL_WEIGHTING: Final[dict[str, float]] = {
    "Branch": 1.0,
    "Call Centre": 1.0,
    "Mobile App": 0.9,
    "Email": 0.9,
    "Social Media": 1.2,
}

# FCA-deadline basis (DR-07): 8 weeks in calendar hours, flag when fewer than 48 h remain.
FINAL_RESPONSE_HOURS: Final[int] = 8 * 7 * 24
DEADLINE_FLAG_HOURS: Final[int] = 48

# Demo policy rules (DR-09). rule_ref values are placeholders; body text is synthetic.
# `applies_to` is the complaint category. A category may map to 0, 1 or 2 rules; two rules with
# different `outcome_hint` represent a conflict.
POLICY_RULES: Final[dict[str, dict[str, Any]]] = {
    "DEMO-RULE-101": {"applies_to": CATEGORIES[0], "outcome_hint": "Uphold", "redress_gbp": 25.0,
                      "text": "Demo rule: a duplicated fee on the same day is refunded."},
    "DEMO-RULE-102": {"applies_to": CATEGORIES[1], "outcome_hint": "Partial Uphold", "redress_gbp": 25.0,
                      "text": "Demo rule: a failed payment with a confirmed charge is partly upheld."},
    "DEMO-RULE-103": {"applies_to": CATEGORIES[2], "outcome_hint": "Uphold", "redress_gbp": 200.0,
                      "text": "Demo rule: an unauthorised transaction reported promptly is upheld."},
    "DEMO-RULE-104": {"applies_to": CATEGORIES[3], "outcome_hint": "Partial Uphold", "redress_gbp": 500.0,
                      "text": "Demo rule: a mortgage servicing error is partly upheld."},
    "DEMO-RULE-105": {"applies_to": CATEGORIES[4], "outcome_hint": "Reject", "redress_gbp": 0.0,
                      "text": "Demo rule: closure completed in line with terms is not upheld."},
    "DEMO-RULE-106": {"applies_to": CATEGORIES[5], "outcome_hint": "Uphold", "redress_gbp": 25.0,
                      "text": "Demo rule: a confirmed data-handling error is upheld."},
    # Conflicting counterpart for category 0 (used only by scenarios flagged policy_conflict).
    "DEMO-RULE-901": {"applies_to": CATEGORIES[0], "outcome_hint": "Reject", "redress_gbp": 0.0,
                      "text": "Demo rule: a fee that matches the tariff is not upheld.",
                      "conflict_pair": True},
}  # fmt: skip

# Relevance the mock returns per rule (DR-10 input). Some are deliberately below 0.95 so that not
# every case is STP-eligible once evidence completeness is applied.
RULE_RELEVANCE: Final[dict[str, float]] = {
    "DEMO-RULE-101": 0.96, "DEMO-RULE-102": 0.90, "DEMO-RULE-103": 0.95,
    "DEMO-RULE-104": 0.88, "DEMO-RULE-105": 0.93, "DEMO-RULE-106": 0.94, "DEMO-RULE-901": 0.92,
}  # fmt: skip
# Evidence sources a rule needs before it can be applied (policy.prompt.md task step 4).
REQUIRED_SOURCES: Final[dict[str, tuple[str, ...]]] = {
    "DEMO-RULE-101": ("t24_transactions",),
    "DEMO-RULE-102": ("t24_transactions",),
    "DEMO-RULE-103": ("t24_transactions",),
    "DEMO-RULE-104": ("crm_case_history",),
    "DEMO-RULE-105": ("crm_case_history",),
    "DEMO-RULE-106": ("crm_case_history",),
    "DEMO-RULE-901": ("t24_transactions",),
}

# Exact boundary used by tests (BR-02): 150 is NOT above the threshold.
HITL_THRESHOLD_GBP: Final[float] = 150.0

BRAND_VOICE_REF: Final[str] = "DEMO-VOICE-001"
SOP_REF: Final[str] = "DEMO-SOP-001"
PRECEDENT_REF_PREFIX: Final[str] = "DEMO-PREC-"
