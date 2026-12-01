"""Mock MCP tool servers (DS-02): Context Studio hybrid query and the in-memory evidence/audit/letter fakes.

DEMO only. Per-case behaviour comes from ``complaints.demo_controls`` and is read here, on the tool side,
never by an agent (agents only see tool results). Supported controls::

    {"policy_rules": "none" | "conflict",      # default: exactly one rule for the category
     "marker_list": "unavailable",             # F-1: vulnerability marker list cannot be retrieved
     "redress_rule": "unavailable",            # F-5: no redress rule retrievable
     "redress_amount": 150.0,                  # the redress rule returns this amount instead of the demo one
     "faults": {"tool:key": "always"|"once"},  # DR-24 per-case fault injection (only when enabled)
     "legal_definition": "unavailable",        # F-9
     "deadline_basis": "unavailable",          # F-9
     "unavailable_sources": ["call_transcripts", ...]}   # evidence outages
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any, Final

from backend.app import demo_knowledge as K
from backend.app.tools import EVIDENCE_SOURCES, LetterStorageError, ToolError

PRECEDENT_REF: Final[str] = f"{K.PRECEDENT_REF_PREFIX}001"

Controls = Mapping[str, Any]
CategoryLookup = Callable[[str], str | None]


def make_knowledge(
    controls: Controls | None = None,
    category_for: CategoryLookup | None = None,
) -> Callable[[str, dict[str, Any]], dict[str, Any]]:
    """Return the ``knowledge`` callable injected into :class:`ToolBelt` (hybrid query backend)."""
    ctl: Controls = controls or {}

    def serve(purpose: str, request: dict[str, Any]) -> dict[str, Any]:
        if purpose == "category_context":
            return {"categories": {k: list(v) for k, v in K.CATEGORY_CUES.items()}}
        if purpose == "priority_criterion":
            return {"default_tier": dict(K.CATEGORY_DEFAULT_TIER), "urgency_cues": list(K.URGENCY_CUES)}
        if purpose == "vulnerability_markers":
            if ctl.get("marker_list") == "unavailable":
                raise ToolError("source_unavailable")
            return {"markers": {k: list(v) for k, v in K.VULNERABILITY_MARKERS.items()}}
        if purpose == "legal_threat_definition":
            if ctl.get("legal_definition") == "unavailable":
                raise ToolError("source_unavailable")
            return {"cues": list(K.LEGAL_CUES)}
        if purpose == "fca_deadline_basis":
            if ctl.get("deadline_basis") == "unavailable":
                raise ToolError("source_unavailable")
            return {"final_response_hours": K.FINAL_RESPONSE_HOURS, "flag_hours": K.DEADLINE_FLAG_HOURS}
        if purpose == "sentiment_scale":
            return {
                "negative_cues": list(K.NEGATIVE_CUES),
                "positive_cues": list(K.POSITIVE_CUES),
                "step": K.SENTIMENT_STEP,
            }
        if purpose == "channel_weighting_definition":
            return {"weights": dict(K.CHANNEL_WEIGHTING)}
        if purpose == "policy_rule":
            return {"rules": _rules_for(ctl, category_for, str(request.get("correlation_id", "")))}
        if purpose == "redress_rule":
            if ctl.get("redress_rule") == "unavailable":
                raise ToolError("source_unavailable")
            rule = K.POLICY_RULES.get(str(request.get("rule_ref", "")))
            if rule is None:
                raise ToolError("not_found")
            override = ctl.get("redress_amount")  # DEMO control: scenario-defined amount
            if (
                isinstance(override, int | float)
                and not isinstance(override, bool)
                and 0 <= override <= 10_000
            ):
                return {"amount_gbp": float(override)}
            return {"amount_gbp": rule["redress_gbp"]}
        if purpose == "precedent":
            return {"precedents": [{"ref": PRECEDENT_REF}]}
        if purpose == "sop":
            return {"sop_ref": K.SOP_REF}
        if purpose == "brand_voice":
            return {"voice_ref": K.BRAND_VOICE_REF}
        raise ToolError("invalid_request")

    return serve


def _rules_for(
    ctl: Controls, category_for: CategoryLookup | None, correlation_id: str
) -> list[dict[str, Any]]:
    """DR-25: the mock resolves the category server-side from the stored Triage handoff."""
    mode = ctl.get("policy_rules")
    category = category_for(correlation_id) if category_for else None
    if mode == "none" or category is None:
        return []
    refs = [
        ref for ref, r in K.POLICY_RULES.items() if r["applies_to"] == category and not r.get("conflict_pair")
    ]
    if mode == "conflict":
        refs += [
            ref for ref, r in K.POLICY_RULES.items() if r["applies_to"] == category and r.get("conflict_pair")
        ]
        if len(refs) < 2:  # only category 0 has a counterpart; others fall back to none
            return []
    return [
        {
            "rule_ref": ref,
            "outcome_hint": K.POLICY_RULES[ref]["outcome_hint"],
            "relevance": K.RULE_RELEVANCE[ref],
            "required_sources": list(K.REQUIRED_SOURCES[ref]),
        }
        for ref in refs
    ]


class InMemoryEvidence:
    """EvidenceStore fake: ``data[source]`` is a list of records (``record_ref``, ``incident_ref``, ...)."""

    def __init__(
        self,
        data: Mapping[str, list[dict[str, Any]]] | None = None,
        unavailable: set[str] | None = None,
    ) -> None:
        self._data = {k: list(v) for k, v in (data or {}).items()}
        self._unavailable = unavailable or set()
        self.queries: list[tuple[str, str, int | None]] = []

    def fetch(
        self, complaint_id: str, source: str, window_days: int | None, anchor: datetime | None
    ) -> list[dict[str, Any]] | None:
        self.queries.append((complaint_id, source, window_days))
        if source not in EVIDENCE_SOURCES or source in self._unavailable:
            return None
        return list(self._data.get(source, []))


class InMemoryAudit:
    """AuditSink fake. Mirrors the ledger contract: returns a reference, keeps no PII."""

    def __init__(self, *, fail: bool = False) -> None:
        self.records: list[dict[str, Any]] = []
        self.fail = fail

    def append(
        self,
        *,
        correlation_id: str,
        complaint_id: str | None,
        actor: str,
        event_type: str,
        refs: dict[str, Any],
        note: str | None,
    ) -> str:
        if self.fail:
            raise RuntimeError("ledger down")
        ref = f"AUD-{len(self.records) + 1:06d}"
        self.records.append(
            {
                "ref": ref,
                "correlation_id": correlation_id,
                "complaint_id": complaint_id,
                "actor": actor,
                "event_type": event_type,
                "refs": refs,
                "note": note,
            }
        )
        return ref


class InMemoryCallLog:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def record(
        self,
        *,
        call_ref: str,
        run_id: str | None,
        caller: str,
        tool: str,
        status: str,
        latency_ms: int,
        error_code: str | None,
    ) -> None:
        self.rows.append(
            {
                "call_ref": call_ref,
                "run_id": run_id,
                "caller": caller,
                "tool": tool,
                "status": status,
                "latency_ms": latency_ms,
                "error_code": error_code,
            }  # fmt: skip
        )


class InMemoryLetters:
    """LetterStore fake. Bodies are kept for the Workbench editor; the handoff carries only the ref."""

    def __init__(self, *, fail: bool = False) -> None:
        self.bodies: dict[str, str] = {}
        self.fail = fail

    def store(self, *, complaint_id: str, run_id: str | None, body: str) -> str:
        if self.fail:
            raise LetterStorageError
        ref = f"LTR-{uuid.uuid4()}"
        self.bodies[ref] = body
        return ref


# Exported for tests that need the demo constants without importing the knowledge module twice.
DEMO_HITL: Final[float] = K.HITL_THRESHOLD_GBP
