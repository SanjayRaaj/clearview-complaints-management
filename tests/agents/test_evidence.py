"""Evidence agent tests (evidence.prompt.md TASK + F-1..F-9)."""

from __future__ import annotations

from typing import Any

import pytest

from agents import evidence, triage
from agents.common import AgentFailure
from backend.app.contracts import validate
from tests.agents.rig import NOW, Rig, reasons

SOURCES = ("t24_transactions", "cams_card_disputes", "crm_case_history", "call_transcripts")


def _t(rig: Rig, text: str = "I was charged twice for the same fee.") -> dict[str, Any]:
    return triage.run(rig.complaint(text), rig.belt("triage-agent"), now=NOW)


def _e(rig: Rig, t: dict[str, Any]) -> dict[str, Any]:
    return evidence.run(t, rig.belt("evidence-agent"), now=NOW)


def test_all_sources_retrieved_no_gap() -> None:
    rig = Rig()
    out = _e(rig, _t(rig))
    assert validate("evidence", out) == []
    assert out["status"] == "completed"
    assert out["payload"]["evidence_gap"] is False
    assert out["payload"]["evidence_package"]["t24_transactions"]["window_days"] == 90
    assert all(out["payload"]["evidence_package"][s]["status"] == "retrieved" for s in SOURCES)
    assert "evidence_gap" not in reasons(out)


def test_only_complaint_id_and_source_are_used_for_queries() -> None:
    rig = Rig()
    _e(rig, _t(rig))
    assert [(c, s) for c, s, _ in rig.store.queries] == [("CMP-0001", s) for s in SOURCES]
    assert [w for _, _, w in rig.store.queries] == [90, None, None, None]


def test_carry_forward_is_unchanged_and_reasons_never_removed() -> None:
    rig = Rig()
    t = _t(rig, "My husband recently died. I was charged twice. I will see my solicitor.")
    out = _e(rig, t)
    assert out["flags"] == t["flags"]
    assert set(t["human_review_reasons"]) <= reasons(out)
    ctx = out["payload"]["triage_context"]
    assert ctx["priority"] == t["payload"]["priority"]["tier"]
    assert ctx["vulnerability_status"] == "vulnerable"
    assert ctx["legal_threat_flag"] is True


@pytest.mark.parametrize("down", SOURCES)
def test_f2_one_source_unavailable_is_a_gap(down: str) -> None:
    rig = Rig(unavailable={down})
    out = _e(rig, _t(rig))
    pkg = out["payload"]["evidence_package"]
    assert pkg[down] == {
        "status": "unavailable",
        "ref": None,
        **({"window_days": 90} if down == SOURCES[0] else {}),
    }
    assert out["payload"]["completeness"]["missing_sources"] == [down]
    assert out["payload"]["evidence_gap"] is True
    assert out["status"] == "completed_with_gaps"
    assert "evidence_gap" in reasons(out)
    assert validate("evidence", out) == []


def test_f3_all_sources_unavailable() -> None:
    rig = Rig(unavailable=set(SOURCES))
    out = _e(rig, _t(rig))
    assert out["errors"] == [{"code": "all_sources_unavailable"}]
    assert {"evidence_gap", "agent_or_tool_failure"} <= reasons(out)


def test_empty_is_reported_empty_and_is_not_by_itself_a_gap() -> None:
    rig = Rig(data={"t24_transactions": [{"record_ref": "T24-1"}]})
    out = _e(rig, _t(rig))
    pkg = out["payload"]["evidence_package"]
    assert pkg["cams_card_disputes"]["status"] == "empty"
    assert out["payload"]["evidence_gap"] is False  # DR-11


def test_f4_inconsistent_dates_are_recorded_by_reference_only() -> None:
    data = {
        "t24_transactions": [{"record_ref": "T24-9", "incident_ref": "INC-7", "event_date": "2026-11-01"}],
        "cams_card_disputes": [{"record_ref": "CAMS-9", "incident_ref": "INC-7", "event_date": "2026-11-03"}],
        "crm_case_history": [{"record_ref": "CRM-9"}],
        "call_transcripts": [{"record_ref": "VER-9"}],
    }
    rig = Rig(data=data)
    out = _e(rig, _t(rig))
    inc = out["payload"]["completeness"]["inconsistencies"]
    assert len(inc) == 1
    assert inc[0]["sources"] == ["t24_transactions", "cams_card_disputes"]
    assert "T24-9" in inc[0]["note"] and "CAMS-9" in inc[0]["note"]
    assert out["payload"]["evidence_gap"] is True
    assert "evidence_gap" in reasons(out)


def test_same_incident_same_date_is_not_an_inconsistency() -> None:
    day = "2026-11-01"
    data = {
        "t24_transactions": [{"record_ref": "T24-9", "incident_ref": "INC-7", "event_date": day}],
        "cams_card_disputes": [{"record_ref": "CAMS-9", "incident_ref": "INC-7", "event_date": day}],
    }
    rig = Rig(data=data)
    assert _e(rig, _t(rig))["payload"]["completeness"]["inconsistencies"] == []


def test_audit_entry_records_the_window_anchor() -> None:
    rig = Rig()
    t = _t(rig)
    _e(rig, t)
    entry = [r for r in rig.audit.records if r["event_type"] == "evidence_completed"][0]
    assert entry["refs"]["window_days"] == 90
    assert entry["refs"]["window_anchor"] == t["timestamps"]["received_at"]  # DR-12


def test_one_transient_source_failure_is_retried() -> None:
    rig = Rig()
    t = _t(rig)
    rig.faults.enabled = True
    rig.faults.faults[("secure-query-executor", "crm_case_history")] = "once"
    out = _e(rig, t)
    assert out["payload"]["evidence_package"]["crm_case_history"]["status"] == "retrieved"


def test_persistent_source_failure_is_unavailable() -> None:
    rig = Rig()
    t = _t(rig)
    rig.faults.enabled = True
    rig.faults.faults[("secure-query-executor", "crm_case_history")] = "always"
    out = _e(rig, t)
    assert out["payload"]["evidence_package"]["crm_case_history"]["status"] == "unavailable"


def test_f1_invalid_input_queries_nothing() -> None:
    rig = Rig()
    t = _t(rig)
    del t["flags"]
    with pytest.raises(AgentFailure) as info:
        _e(rig, t)
    assert info.value.code == "invalid_input"
    assert rig.store.queries == []


def test_f1_input_addressed_to_another_agent() -> None:
    rig = Rig()
    t = _t(rig)
    t["to_agent"] = {"agent_id": "policy-agent"}  # schema-valid shape would reject this value
    with pytest.raises(AgentFailure) as info:
        _e(rig, t)
    assert info.value.code == "invalid_input"
    assert rig.store.queries == []


def test_f7_audit_failure_means_no_handoff() -> None:
    rig = Rig()
    t = _t(rig)
    rig.audit.fail = True
    with pytest.raises(AgentFailure) as info:
        _e(rig, t)
    assert info.value.code == "audit_write_failed"


def test_f8_schema_invalid_fault() -> None:
    rig = Rig()
    t = _t(rig)
    rig.faults.enabled = True
    rig.faults.faults[("agent", "evidence-agent:schema_invalid")] = "always"
    with pytest.raises(AgentFailure) as info:
        _e(rig, t)
    assert info.value.code == "schema_invalid"


def test_evidence_agent_cannot_call_the_hybrid_query_tool() -> None:
    from backend.app.tools import ToolNotPermittedError

    rig = Rig()
    with pytest.raises(ToolNotPermittedError):
        rig.belt("evidence-agent").hybrid_query("policy_rule")
