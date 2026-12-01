"""Evidence Agent (ATS7-ATS11). DEMO: queries four mock sources through ``secure-query-executor``.

Behaviour follows specs/04-prompt-contracts/evidence.prompt.md. The agent passes only ``complaint_id`` and
the source name (DR-21). It reads record references and dates only, never record content, and it never
modifies carried-forward Triage values.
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
from backend.app.tools import EVIDENCE_SOURCES, ToolBelt, ToolError

AGENT_ID: Final[str] = "evidence-agent"
WINDOW_DAYS: Final[int] = 90


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def _inconsistencies(per_source: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """DR-26: the same incident_ref in two or more sources with different event_date values."""
    seen: dict[str, dict[str, set[str]]] = {}
    refs: dict[str, dict[str, str]] = {}
    for source, records in per_source.items():
        for rec in records:
            incident, day = rec.get("incident_ref"), rec.get("event_date")
            if not incident or not day:
                continue
            seen.setdefault(incident, {}).setdefault(source, set()).add(str(day))
            refs.setdefault(incident, {})[source] = str(rec.get("record_ref", ""))
    out: list[dict[str, Any]] = []
    for incident in sorted(seen):
        by_source = seen[incident]
        if len(by_source) < 2:
            continue
        if len({d for days in by_source.values() for d in days}) < 2:
            continue
        sources = [s for s in EVIDENCE_SOURCES if s in by_source]
        record_refs = ", ".join(refs[incident][s] for s in sources if refs[incident].get(s))
        note = f"incident {incident}: event dates differ between sources (records {record_refs})"
        out.append({"sources": sources, "note": note})
    return out


def run(
    triage: dict[str, Any],
    tools: ToolBelt,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return a schema-valid Evidence handoff, or raise :class:`AgentFailure`."""
    clock = now or datetime.now(UTC)
    check_upstream(agent_id=AGENT_ID, schema_name="triage", document=triage, expected_to=AGENT_ID)  # F-1

    complaint_id: str = triage["complaint_id"]
    correlation_id: str = triage["correlation_id"]
    anchor = _parse(triage["timestamps"]["received_at"])  # DR-12: window anchored on received_at

    package: dict[str, dict[str, Any]] = {}
    per_source: dict[str, list[dict[str, Any]]] = {}
    own_refs: list[str] = []
    notes: list[str] = []

    for source in EVIDENCE_SOURCES:  # DR-22: sequential
        entry: dict[str, Any]
        try:
            result = tools.query_source(source, anchor)
        except ToolError:
            entry = {"status": "unavailable", "ref": None}  # F-2 / F-5 / F-6
            notes.append(f"source_unavailable:{source}")
        else:
            records = [r for r in result.data.get("records", []) if isinstance(r, dict)]
            per_source[source] = records
            own_refs.append(result.call_ref)
            entry = {
                "status": "retrieved" if records else "empty",
                "ref": result.call_ref,
                "retrieved_at": iso(clock),
            }
        if source == "t24_transactions":
            entry["window_days"] = WINDOW_DAYS
        package[source] = entry

    statuses = [package[s]["status"] for s in EVIDENCE_SOURCES]
    missing = [s for s in EVIDENCE_SOURCES if package[s]["status"] == "unavailable"]
    inconsistencies = _inconsistencies(per_source)
    gap = bool(missing or inconsistencies)  # DR-11: empty alone is not a gap
    all_down = len(missing) == len(EVIDENCE_SOURCES)

    reasons = ordered_reasons(
        triage["human_review_reasons"],  # carried, never removed
        ["evidence_gap"] if gap else [],
        ["agent_or_tool_failure"] if all_down else [],
    )
    evidence_refs = unique([*triage["evidence_refs"], *own_refs])

    audit_ref = write_audit(
        agent_id=AGENT_ID,
        tools=tools,
        complaint_id=complaint_id,
        correlation_id=correlation_id,
        event_type="evidence_completed",
        evidence_refs=evidence_refs,
        notes=unique(notes),
        extra={"window_anchor": iso(anchor), "window_days": WINDOW_DAYS, "missing_sources": missing},
    )

    payload_in = triage["payload"]
    handoff: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "handoff_id": new_id("HO-EVD"),
        "complaint_id": complaint_id,
        "correlation_id": correlation_id,
        "from_agent": {"agent_id": AGENT_ID, "agent_run_id": tools.agent_run_id or new_id("AR")},
        "to_agent": {"agent_id": "policy-agent"},
        "status": "completed_with_gaps" if gap else "completed",
        "timestamps": {
            "received_at": triage["timestamps"]["received_at"],
            "completed_at": iso(clock),
            "handoff_at": iso(clock),
        },
        "payload": {
            "triage_context": {
                "priority": payload_in["priority"]["tier"],
                "vulnerability_status": payload_in["vulnerability"]["status"],
                "legal_threat_flag": payload_in["legal_threat_flag"],
            },
            "evidence_package": package,
            "completeness": {"missing_sources": missing, "inconsistencies": inconsistencies},
            "evidence_gap": gap,
        },
        "confidence": conf.evidence(statuses, len(inconsistencies)),
        "evidence_refs": evidence_refs,
        "audit_refs": unique([*triage["audit_refs"], audit_ref]),
        "mcp_calls": list(tools.mcp_calls),
        "flags": dict(triage["flags"]),  # INV-04: carried unchanged
        "human_review_reasons": reasons,
    }
    if all_down:
        handoff["errors"] = [{"code": "all_sources_unavailable"}]  # F-3
    return finalize(
        agent_id=AGENT_ID, schema_name="evidence", handoff=handoff, tools=tools, audit_ref=audit_ref
    )


__all__ = ["AgentFailure", "run"]
