"""Orchestrator on real PostgreSQL: state machine, audit, exception queue, re-triage, privileges."""

from __future__ import annotations

from typing import Any

import psycopg
import pytest

from backend.app.contracts import validate
from backend.app.orchestrator import CaseNotRunnableError, Orchestrator
from backend.app.tools import FaultPlan
from tests.integration.conftest import add_complaint

Conns = tuple[psycopg.Connection[Any], psycopg.Connection[Any]]


def _row(admin: psycopg.Connection[Any], sql: str, *params: Any) -> dict[str, Any]:
    row = admin.execute(sql, params).fetchone()
    assert row is not None
    return dict(row)


def test_happy_path_ends_in_pending_human_review(orch: Orchestrator, admin: psycopg.Connection[Any]) -> None:
    add_complaint(admin)
    result = orch.run_case("CMP-0001")
    assert result.complaint_status == "PendingHumanReview"
    assert result.status in ("completed", "completed_with_gaps")
    assert list(result.handoffs) == ["triage-agent", "evidence-agent", "policy-agent", "draft-agent"]
    assert (
        _row(admin, "SELECT status FROM complaints WHERE complaint_id = 'CMP-0001'")["status"]
        == "PendingHumanReview"
    )
    assert _row(admin, "SELECT count(*) AS n FROM dispatches")["n"] == 0  # nothing dispatched (DS-01)


def test_every_stored_handoff_validates_against_its_schema(
    orch: Orchestrator, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin)
    orch.run_case("CMP-0001")
    rows = admin.execute("SELECT schema_name, payload, valid FROM handoffs ORDER BY validated_at").fetchall()
    assert [r["schema_name"] for r in rows] == ["triage", "evidence", "policy", "draft"]
    for r in rows:
        assert r["valid"] is True
        assert validate(r["schema_name"], r["payload"]) == []


def test_four_agent_runs_only_and_projection(orch: Orchestrator, admin: psycopg.Connection[Any]) -> None:
    add_complaint(admin)
    orch.run_case("CMP-0001")
    agents = [
        r["agent_id"] for r in admin.execute("SELECT agent_id FROM agent_runs ORDER BY started_at").fetchall()
    ]
    assert agents == ["triage-agent", "evidence-agent", "policy-agent", "draft-agent"]
    c = _row(admin, "SELECT * FROM complaints WHERE complaint_id = 'CMP-0001'")
    assert c["category"] == "Duplicate charges & wrong fees"
    assert c["priority"] == "P3"
    assert float(c["redress_amount_gbp"]) == 25.0
    assert c["vulnerability_status"] == "not_vulnerable"


def test_audit_ledger_written_before_each_handoff_and_chain_verifies(
    orch: Orchestrator, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin)
    orch.run_case("CMP-0001")
    events = [
        r["event_type"] for r in admin.execute("SELECT event_type FROM audit_ledger ORDER BY seq").fetchall()
    ]
    assert events == ["triage_completed", "evidence_completed", "policy_completed", "draft_completed"]
    ok = _row(admin, "SELECT * FROM audit_verify()")
    assert ok["ok"] is True and ok["checked"] == 4
    draft = _row(admin, "SELECT payload FROM handoffs WHERE schema_name = 'draft'")["payload"]
    assert draft["audit_refs"][-1].startswith("AUD-")


def test_mcp_calls_are_logged_and_notification_service_never_called(
    orch: Orchestrator, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin)
    orch.run_case("CMP-0001")
    tools = {r["tool"] for r in admin.execute("SELECT DISTINCT tool FROM mcp_call_log").fetchall()}
    assert tools == {"secure-query-executor", "context-broker-hybrid-query", "audit-logger"}
    callers = {
        (r["caller"], r["tool"]) for r in admin.execute("SELECT caller, tool FROM mcp_call_log").fetchall()
    }
    assert ("evidence-agent", "secure-query-executor") in callers
    assert not any(c == "triage-agent" and t == "secure-query-executor" for c, t in callers)


def test_letter_body_is_stored_only_in_letter_versions(
    orch: Orchestrator, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin)
    result = orch.run_case("CMP-0001")
    ref = result.handoffs["draft-agent"]["payload"]["letter"]["draft_ref"]
    body = _row(
        admin,
        "SELECT v.body FROM letters l JOIN letter_versions v USING (letter_id) WHERE l.draft_ref = %s",
        ref,
    )["body"]
    assert "Thank you for getting in touch" in body
    assert body not in str(result.handoffs["draft-agent"])


def test_vulnerable_case_raises_alert_and_hard_stop(
    orch: Orchestrator, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin, text="My husband recently died. I was charged twice for the same fee.")
    result = orch.run_case("CMP-0001")
    draft = result.handoffs["draft-agent"]
    assert draft["payload"]["hard_stops"]["vulnerable_customer"] is True
    assert draft["to"] == "human_review"
    alert = _row(admin, "SELECT alert_type FROM alerts")
    assert alert["alert_type"] == "vulnerable"
    assert _row(admin, "SELECT flag_vulnerable FROM complaints")["flag_vulnerable"] is True


def test_unknown_vulnerability_has_its_own_alert(orch: Orchestrator, admin: psycopg.Connection[Any]) -> None:
    add_complaint(admin, controls={"marker_list": "unavailable"})
    orch.run_case("CMP-0001")
    types = {r["alert_type"] for r in admin.execute("SELECT alert_type FROM alerts").fetchall()}
    assert types == {"vulnerability_undetermined"}
    assert _row(admin, "SELECT vulnerability_status FROM complaints")["vulnerability_status"] == "unknown"


def test_source_outage_flows_through_as_an_evidence_gap(
    orch: Orchestrator, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin, controls={"unavailable_sources": ["call_transcripts"]})
    result = orch.run_case("CMP-0001")
    evd = result.handoffs["evidence-agent"]
    assert evd["payload"]["completeness"]["missing_sources"] == ["call_transcripts"]
    assert "evidence_gap" in result.handoffs["draft-agent"]["human_review_reasons"]
    assert result.complaint_status == "PendingHumanReview"


def test_ninety_day_window_excludes_older_t24_rows(
    orch: Orchestrator, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin, sources=("cams_card_disputes", "crm_case_history", "call_transcripts"))
    admin.execute(
        "INSERT INTO src_t24 (complaint_id, record_ref, txn_at, txn_type, amount_gbp) "
        "VALUES ('CMP-0001', 'T24-OLD', now() - interval '400 days', 'fee', 1)"
    )
    result = orch.run_case("CMP-0001")
    t24 = result.handoffs["evidence-agent"]["payload"]["evidence_package"]["t24_transactions"]
    assert t24["status"] == "empty"  # only a row outside the 90-day window exists
    assert t24["window_days"] == 90


def test_policy_citation_is_a_logged_hybrid_call(orch: Orchestrator, admin: psycopg.Connection[Any]) -> None:
    add_complaint(admin)
    result = orch.run_case("CMP-0001")
    cite = result.handoffs["policy-agent"]["payload"]["recommendation"]["fca_disp_citations"][0]
    row = _row(admin, "SELECT tool, caller FROM mcp_call_log WHERE call_ref = %s", cite["source_ref"])
    assert row == {"tool": "context-broker-hybrid-query", "caller": "policy-agent"}


# --- failure handling -------------------------------------------------------------------------------


def test_agent_failure_goes_to_exception_queue_and_is_not_dispatched(
    conns: Conns, admin: psycopg.Connection[Any]
) -> None:
    faults = FaultPlan(enabled=True, faults={("context-broker-hybrid-query", "category_context"): "always"})
    orch = Orchestrator(conns[0], conns[1], faults=faults)
    add_complaint(admin)
    result = orch.run_case("CMP-0001")
    assert result.status == "failed"
    assert result.complaint_status == "ExceptionQueue"
    assert result.failure is not None
    assert result.failure["agent_failure"]["code"] == "mcp_unavailable"
    q = _row(admin, "SELECT code, agent_id, state FROM exception_queue")
    assert q == {"code": "mcp_unavailable", "agent_id": "triage-agent", "state": "open"}
    assert _row(admin, "SELECT count(*) AS n FROM handoffs")["n"] == 0
    assert _row(admin, "SELECT count(*) AS n FROM dispatches")["n"] == 0


def test_audit_outage_stops_the_pipeline(conns: Conns, admin: psycopg.Connection[Any]) -> None:
    faults = FaultPlan(enabled=True, faults={("audit-logger", "write"): "always"})
    orch = Orchestrator(conns[0], conns[1], faults=faults)
    add_complaint(admin)
    result = orch.run_case("CMP-0001")
    assert result.failure is not None and result.failure["agent_failure"]["code"] == "audit_write_failed"
    assert _row(admin, "SELECT status FROM complaints")["status"] == "ExceptionQueue"


def test_schema_invalid_fault_never_stores_a_handoff(conns: Conns, admin: psycopg.Connection[Any]) -> None:
    faults = FaultPlan(enabled=True, faults={("agent", "policy-agent:schema_invalid"): "always"})
    orch = Orchestrator(conns[0], conns[1], faults=faults)
    add_complaint(admin)
    result = orch.run_case("CMP-0001")
    assert result.failure is not None and result.failure["agent_failure"]["code"] == "schema_invalid"
    stored = [
        r["schema_name"] for r in admin.execute("SELECT schema_name FROM handoffs ORDER BY validated_at")
    ]
    assert stored == ["triage", "evidence"]  # nothing from policy or draft


def test_faults_are_ignored_unless_enabled(conns: Conns, admin: psycopg.Connection[Any]) -> None:
    faults = FaultPlan(enabled=False, faults={("audit-logger", "write"): "always"})
    orch = Orchestrator(conns[0], conns[1], faults=faults)
    add_complaint(admin)
    assert orch.run_case("CMP-0001").complaint_status == "PendingHumanReview"  # DR-24


def test_unexpected_error_is_generic_and_queued(
    conns: Conns, admin: psycopg.Connection[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    import agents.triage as triage_mod

    def boom(*_: Any, **__: Any) -> Any:
        raise RuntimeError("secret-internal-detail postgres://<user>:<pw>@host")

    monkeypatch.setattr(triage_mod, "run", boom)
    orch = Orchestrator(conns[0], conns[1])
    add_complaint(admin)
    result = orch.run_case("CMP-0001")
    assert result.failure is not None
    assert result.failure["agent_failure"]["code"] == "orchestrator_error"
    assert "secret-internal-detail" not in str(result.failure)
    assert _row(admin, "SELECT code FROM exception_queue")["code"] == "orchestrator_error"


# --- runnable state / re-triage ---------------------------------------------------------------------


def test_unknown_or_non_received_case_is_not_runnable(
    orch: Orchestrator, admin: psycopg.Connection[Any]
) -> None:
    with pytest.raises(CaseNotRunnableError):
        orch.run_case("CMP-0999")
    add_complaint(admin)
    orch.run_case("CMP-0001")
    with pytest.raises(CaseNotRunnableError):
        orch.run_case("CMP-0001")  # already PendingHumanReview


def test_retriage_creates_attempt_two_and_keeps_attempt_one(
    orch: Orchestrator, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin)
    first = orch.run_case("CMP-0001")
    admin.execute(
        "UPDATE complaints SET status = 'Received' WHERE complaint_id = 'CMP-0001'"
    )  # API does this (DR-13)
    second = orch.run_case("CMP-0001", retriage_reason="reviewer reason ref", prior_run_id=first.run_id)
    assert (first.attempt_no, second.attempt_no) == (1, 2)
    runs = admin.execute(
        "SELECT attempt_no, status, prior_run_id FROM pipeline_runs ORDER BY attempt_no"
    ).fetchall()
    assert len(runs) == 2 and runs[1]["prior_run_id"] is not None
    assert _row(admin, "SELECT count(*) AS n FROM handoffs")["n"] == 8  # attempt 1 is retained
    assert first.correlation_id != second.correlation_id


# --- least privilege --------------------------------------------------------------------------------


def test_app_role_cannot_write_the_ledger_or_read_ground_truth(conns: Conns) -> None:
    app, _ = conns
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        app.execute("INSERT INTO audit_ledger (actor, event_type) VALUES ('x', 'y')")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        app.execute("SELECT * FROM ground_truth")


def test_audit_role_cannot_touch_application_tables(conns: Conns) -> None:
    _, audit = conns
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        audit.execute("SELECT * FROM complaints")
