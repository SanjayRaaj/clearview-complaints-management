"""HTTP API tests on real PostgreSQL with real roles (T-2.4 .. T-2.9, T-4.7, T-4.8). Synthetic data only."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from backend.app import api as api_module
from backend.app.auth import RoleGuard
from backend.app.main import RedactingFilter, create_app
from backend.app.review import ALL_STATES, TRANSITIONS, check_transition
from backend.app.settings import Settings
from tests.integration.conftest import _role_uri, add_complaint

Conns = tuple[psycopg.Connection[Any], psycopg.Connection[Any]]
SECRET = "example-test-only-" + "x" * 32  # noqa: S105 - placeholder, never a real credential
INJECTION = "<script>alert(1)</script>"


@pytest.fixture
def client(migrated_db: str, conns: Conns, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("DEMO_NOW", "2026-11-30T12:00:00Z")
    settings = Settings(
        app_dsn=_role_uri(migrated_db, "app_rw"),
        audit_dsn=_role_uri(migrated_db, "audit_writer"),
        jwt_secret=SECRET,
        demo_auth_enabled=True,
        bind_host="127.0.0.1",
        bind_port=8000,
        fault_injection=True,
    )
    with TestClient(create_app(settings), raise_server_exceptions=False) as c:
        yield c


def headers(client: TestClient, role: str = "analyst", subject: str = "analyst.one") -> dict[str, str]:
    res = client.post("/auth/demo-token", json={"subject": subject, "role": role})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def faults(client: TestClient) -> Any:
    return client.app.state.faults  # type: ignore[attr-defined]


def run(client: TestClient, cid: str, role: str = "analyst") -> dict[str, Any]:
    res = client.post(f"/complaints/{cid}/runs", headers=headers(client, role))
    assert res.status_code == 200, res.text
    body: dict[str, Any] = res.json()
    return body


def review(client: TestClient, cid: str) -> dict[str, Any]:
    res = client.get(f"/cases/{cid}/review", headers=headers(client, "supervisor", "super.one"))
    assert res.status_code == 200, res.text
    body: dict[str, Any] = res.json()
    return body


def ack_all(client: TestClient, cid: str) -> list[str]:
    pending = review(client, cid)["draft"]["unacknowledged_reasons"]
    if pending:
        res = client.post(
            f"/cases/{cid}/acknowledge-reasons", headers=headers(client), json={"reasons": pending}
        )
        assert res.status_code == 200, res.text
    return list(pending)


def decide(
    client: TestClient, cid: str, pathway: str, reason: str | None = None, role: str = "analyst"
) -> Any:
    payload: dict[str, Any] = {"pathway": pathway}
    if reason is not None:
        payload["reason"] = reason
    return client.post(f"/cases/{cid}/decision", headers=headers(client, role), json=payload)


def status_of(admin: psycopg.Connection[Any], cid: str) -> str:
    row = admin.execute("SELECT status FROM complaints WHERE complaint_id = %s", (cid,)).fetchone()
    assert row is not None
    return str(row["status"])


# -- route inventory, auth, generic errors ------------------------------------------------------------
def test_every_route_has_an_explicit_role_guard_except_health_and_token(client: TestClient) -> None:
    open_paths = {"/healthz", "/auth/demo-token"}
    for route in client.app.routes:  # type: ignore[attr-defined]
        if not isinstance(route, APIRoute) or route.path in open_paths:
            continue
        guards = [d.call for d in route.dependant.dependencies if isinstance(d.call, RoleGuard)]
        assert guards, f"{route.methods} {route.path} has no RoleGuard"
        assert all(g.allowed_roles for g in guards)


def test_anonymous_and_bad_tokens_get_401_without_detail(client: TestClient) -> None:
    for token in ("", "Bearer ", "Bearer abc.def.ghi", "Basic dXNlcjpwYXNz"):
        res = client.get("/complaints", headers={"Authorization": token} if token else {})
        assert res.status_code == 401
        assert res.json() == {"error": "Unauthorised"}


def test_token_with_wrong_audience_or_secret_is_rejected(client: TestClient) -> None:
    import jwt

    good = headers(client)["Authorization"].split()[1]
    claims = jwt.decode(good, options={"verify_signature": False})
    for bad in (
        jwt.encode({**claims, "aud": "other"}, SECRET, algorithm="HS256"),
        jwt.encode(claims, "y" * 40, algorithm="HS256"),
        jwt.encode({**claims, "exp": 1}, SECRET, algorithm="HS256"),
    ):
        assert client.get("/complaints", headers={"Authorization": f"Bearer {bad}"}).status_code == 401


def test_demo_token_endpoint_is_absent_when_disabled(client: TestClient) -> None:
    client.app.state.settings = Settings(  # type: ignore[attr-defined]
        **{**client.app.state.settings.__dict__, "demo_auth_enabled": False}  # type: ignore[attr-defined]
    )
    assert client.post("/auth/demo-token", json={"subject": "abc", "role": "analyst"}).status_code == 404


def test_supervisor_is_read_only(client: TestClient, admin: psycopg.Connection[Any]) -> None:
    add_complaint(admin)
    run(client, "CMP-0001")
    assert decide(client, "CMP-0001", "escalate_investigations", "r", role="supervisor").status_code == 403
    assert client.post("/complaints/CMP-0001/runs", headers=headers(client, "supervisor")).status_code == 403


def test_unexpected_error_returns_generic_body(
    client: TestClient, admin: psycopg.Connection[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    add_complaint(admin)

    def boom(*_: Any, **__: Any) -> None:
        raise RuntimeError("SELECT secret FROM /etc/passwd host=db.internal")

    monkeypatch.setattr(api_module, "Orchestrator", boom)
    res = client.post("/complaints/CMP-0001/runs", headers=headers(client))
    assert res.status_code == 500
    assert res.json() == {"error": "Internal error"}
    assert "passwd" not in res.text and "db.internal" not in res.text


def test_validation_errors_do_not_echo_input_and_unknown_fields_are_rejected(client: TestClient) -> None:
    res = client.get("/complaints", params={"status": "<b>x</b>"}, headers=headers(client))
    assert res.status_code == 422 and res.json() == {"error": "Invalid request"}
    assert "<b>" not in res.text
    res = client.post(
        "/cases/CMP-0001/decision",
        headers=headers(client),
        json={"pathway": "escalate_investigations", "reason": "x", "extra": 1},
    )
    assert res.status_code == 422


def test_oversized_body_is_rejected_and_headers_are_set(client: TestClient) -> None:
    big = {"body": "a" * 70_000}
    res = client.put("/cases/CMP-0001/letter", headers=headers(client), json=big)
    assert res.status_code == 413
    ok = client.get("/healthz")
    assert ok.headers["x-content-type-options"] == "nosniff"
    assert ok.headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in ok.headers["content-security-policy"]


def test_log_filter_redacts_tokens_and_secrets() -> None:
    record = logging.LogRecord(
        "clearview.api",
        logging.INFO,
        __file__,
        1,
        "auth Bearer abc.def.ghi password=hunter2 eyJhbGciOi.eyJzdWIiOi.sig",
        None,
        None,
    )
    RedactingFilter().filter(record)
    out = record.getMessage()
    assert "hunter2" not in out and "abc.def.ghi" not in out and "eyJhbGciOi" not in out


# -- complaints list and detail --------------------------------------------------------------------------
def test_list_filters_pagination_and_text_exclusion(
    client: TestClient, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin, "CMP-0001", channel="Email")
    add_complaint(admin, "CMP-0002", channel="Branch")
    add_complaint(admin, "CMP-0003", text="My husband recently died. I was charged twice for the same fee.")
    for cid in ("CMP-0001", "CMP-0002", "CMP-0003"):
        run(client, cid)
    h = headers(client, "supervisor", "super.one")
    body = client.get(
        "/complaints", headers=h, params={"page_size": 2, "sort": "complaint_id", "order": "asc"}
    ).json()
    assert body["total"] == 3 and len(body["items"]) == 2 and body["page"] == 1
    assert all("complaint_text" not in item for item in body["items"])
    assert [i["complaint_id"] for i in body["items"]] == ["CMP-0001", "CMP-0002"]
    only_vuln = client.get("/complaints", headers=h, params={"vulnerability": "vulnerable"}).json()
    assert [i["complaint_id"] for i in only_vuln["items"]] == ["CMP-0003"]
    both = client.get(
        "/complaints", headers=h, params={"channel": "Branch", "vulnerability": "vulnerable"}
    ).json()
    assert both["total"] == 0  # AND semantics
    for bad in ({"priority": "P9"}, {"status": "Done"}, {"channel": "Fax"}, {"sentiment_band": "x"},
                {"vulnerability": "maybe"}, {"page_size": 1000}, {"sort": "complaint_text"}):  # fmt: skip
        assert client.get("/complaints", headers=h, params=bad).status_code == 422
    detail = client.get("/complaints/CMP-0001", headers=h).json()
    assert "charged twice" in detail["complaint_text"]
    assert client.get("/complaints/CMP-9999", headers=h).status_code == 404
    assert client.get("/complaints/bad-id", headers=h).status_code == 422


def test_list_matches_a_sql_oracle_for_filter_combinations(
    client: TestClient, admin: psycopg.Connection[Any]
) -> None:
    texts = [
        "I was charged twice for the same fee.",
        "My husband recently died. I was charged twice for the same fee.",
        "The ATM kept my card and the payment failed.",
    ]
    channels = ["Email", "Branch", "Mobile App"]
    for i in range(6):
        add_complaint(admin, f"CMP-{i + 1:04d}", text=texts[i % 3], channel=channels[i % 3])
        run(client, f"CMP-{i + 1:04d}")
    h = headers(client, "supervisor", "super.one")
    for combo in (
        {},
        {"priority": "P1"},
        {"priority": "P2"},
        {"priority": "P3"},
        {"channel": "Email"},
        {"channel": "Branch", "status": "PendingHumanReview"},
        {"sentiment_band": "negative"},
        {"sentiment_band": "neutral"},
        {"vulnerability": "vulnerable"},
        {"vulnerability": "not_vulnerable", "channel": "Email"},
        {"status": "PendingHumanReview", "priority": "P2", "channel": "Mobile App"},
    ):
        cols = {"vulnerability": "vulnerability_status"}
        where = " AND ".join(f"{cols.get(k, k)} = %s" for k in combo) or "TRUE"
        expected = {
            r["complaint_id"]
            for r in admin.execute(
                f"SELECT complaint_id FROM complaints WHERE {where}",  # noqa: S608
                list(combo.values()),
            ).fetchall()
        }
        got = client.get("/complaints", headers=h, params={**combo, "page_size": 100}).json()
        assert {i["complaint_id"] for i in got["items"]} == expected, combo


# -- runs and monitors ------------------------------------------------------------------------------------
def test_run_endpoints_handoffs_mcp_calls_and_latency(
    client: TestClient, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin)
    out = run(client, "CMP-0001")
    assert out["status"] == "PendingHumanReview" and out["attempt_no"] == 1 and out["already_run"] is False
    h = headers(client, "supervisor", "super.one")
    runs = client.get("/complaints/CMP-0001/runs", headers=h).json()["runs"]
    assert [r["attempt_no"] for r in runs] == [1]
    detail = client.get(f"/runs/{out['run_id']}", headers=h).json()
    assert [a["agent_id"] for a in detail["agents"]] == [
        "triage-agent", "evidence-agent", "policy-agent", "draft-agent",
    ]  # fmt: skip
    assert all(a["latency_ms"] is not None and a["latency_ms"] >= 0 for a in detail["agents"])
    assert detail["total_latency_ms"] is not None
    handoffs = client.get(f"/runs/{out['run_id']}/handoffs", headers=h).json()["handoffs"]
    assert [x["schema_name"] for x in handoffs] == ["triage", "evidence", "policy", "draft"]
    assert all(x["valid"] for x in handoffs)
    calls = client.get(f"/runs/{out['run_id']}/mcp-calls", headers=h).json()["calls"]
    assert calls and "notification-service" not in {c["tool"] for c in calls}
    assert client.get("/runs/not-a-uuid", headers=h).status_code == 422
    monitor = client.get("/monitor/agents", headers=h).json()
    assert [a["agent_id"] for a in monitor["agents"]] == [
        "triage-agent", "evidence-agent", "policy-agent", "draft-agent",
    ]  # fmt: skip
    assert all(a["total"] == 1 for a in monitor["agents"])


def test_rerunning_a_case_is_idempotent(client: TestClient, admin: psycopg.Connection[Any]) -> None:
    add_complaint(admin)
    first = run(client, "CMP-0001")
    again = run(client, "CMP-0001")
    assert again["already_run"] is True and again["run_id"] == first["run_id"]
    n = admin.execute("SELECT count(*) AS n FROM pipeline_runs").fetchone()
    assert n is not None and n["n"] == 1
    assert client.post("/complaints/CMP-7777/runs", headers=headers(client)).status_code == 404


def test_batch_requires_operator_role_and_completes_every_case(
    client: TestClient, admin: psycopg.Connection[Any]
) -> None:
    for i in range(1, 11):
        add_complaint(admin, f"CMP-{i:04d}")
    assert (
        client.post(
            "/runs/batch", headers=headers(client, "analyst"), json={"all_received": True}
        ).status_code
        == 403
    )
    assert client.post("/runs/batch", json={"all_received": True}).status_code == 401
    lead = headers(client, "lead", "lead.one")
    assert client.post("/runs/batch", headers=lead, json={}).status_code == 422
    res = client.post("/runs/batch", headers=lead, json={"all_received": True, "limit": 10})
    assert res.status_code == 200
    body = res.json()
    assert body["requested"] == 10
    assert set(body["summary"]) <= {"PendingHumanReview", "ExceptionQueue"}
    again = client.post("/runs/batch", headers=lead, json={"complaint_ids": ["CMP-0001", "CMP-0002"]}).json()
    assert all(r["already_run"] for r in again["results"])
    n = admin.execute("SELECT count(*) AS n FROM pipeline_runs").fetchone()
    assert n is not None and n["n"] == 10


# -- review gate and dispatch ----------------------------------------------------------------------------
def test_approve_requires_every_reason_acknowledged_then_dispatches_in_order(
    client: TestClient, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin, text="My husband recently died. I was charged twice for the same fee.")
    run(client, "CMP-0001")
    view = review(client, "CMP-0001")
    assert "vulnerable_customer" in view["draft"]["review_reasons"]
    assert view["draft"]["band"] is None and view["draft"]["required_authority"] is None  # DR-08
    blocked = decide(client, "CMP-0001", "approve_dispatch")
    assert blocked.status_code == 409 and blocked.json() == {"error": "Conflict"}
    assert status_of(admin, "CMP-0001") == "PendingHumanReview"
    assert admin.execute("SELECT count(*) AS n FROM dispatches").fetchone()["n"] == 0  # type: ignore[index]
    assert admin.execute("SELECT count(*) AS n FROM review_decisions").fetchone()["n"] == 0  # type: ignore[index]
    calls = admin.execute(
        "SELECT count(*) AS n FROM mcp_call_log WHERE tool = 'notification-service'"
    ).fetchone()
    assert calls is not None and calls["n"] == 0

    ack_all(client, "CMP-0001")
    ok = decide(client, "CMP-0001", "approve_dispatch")
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "Dispatched" and ok.json()["notification_ref"].startswith("NS-")
    assert status_of(admin, "CMP-0001") == "Dispatched"
    d = admin.execute("SELECT attempt_no, status FROM dispatches").fetchall()
    assert [(x["attempt_no"], x["status"]) for x in d] == [(1, "sent")]
    ledger = [
        r["event_type"]
        for r in admin.execute(
            "SELECT event_type FROM audit_ledger WHERE actor LIKE 'review-service:%' ORDER BY seq"
        ).fetchall()
    ]
    assert ledger.index("review_decision") < ledger.index("dispatch")  # TC-AUD-03
    assert ledger.index("reasons_acknowledged") < ledger.index("review_decision")
    assert client.get("/audit/verify", headers=headers(client)).json()["ok"] is True
    # terminal: a second decision is an illegal transition
    assert decide(client, "CMP-0001", "approve_dispatch").status_code == 409
    assert decide(client, "CMP-0001", "escalate_investigations", "x").status_code == 409


def test_acknowledging_a_reason_the_case_does_not_have_is_rejected(
    client: TestClient, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin)
    run(client, "CMP-0001")
    view = review(client, "CMP-0001")
    absent = next(
        r for r in ("legal_threat", "vulnerable_customer") if r not in view["draft"]["review_reasons"]
    )
    res = client.post(
        "/cases/CMP-0001/acknowledge-reasons", headers=headers(client), json={"reasons": [absent]}
    )
    assert res.status_code == 422
    assert client.post(
        "/cases/CMP-0001/acknowledge-reasons", headers=headers(client), json={"reasons": ["made_up"]}
    ).status_code == 422  # fmt: skip


def test_decision_on_a_case_that_is_not_pending_is_409_and_writes_nothing(
    client: TestClient, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin)
    for pathway, reason in (
        ("approve_dispatch", None),
        ("escalate_investigations", "r"),
        ("request_retriage", "r"),
    ):
        assert decide(client, "CMP-0001", pathway, reason).status_code == 409
    assert status_of(admin, "CMP-0001") == "Received"
    assert admin.execute("SELECT count(*) AS n FROM review_decisions").fetchone()["n"] == 0  # type: ignore[index]
    assert admin.execute("SELECT count(*) AS n FROM audit_ledger").fetchone()["n"] == 0  # type: ignore[index]


def test_state_machine_table_over_all_state_pairs() -> None:
    for current in ALL_STATES:
        for target in ALL_STATES:
            if (current, target) in TRANSITIONS:
                check_transition(current, target)
            else:
                with pytest.raises(Exception, match="illegal_transition"):
                    check_transition(current, target)
    assert ("Received", "Dispatched") not in TRANSITIONS
    assert not any(src in ("Dispatched", "Investigations") for src, _ in TRANSITIONS)  # terminal states
    assert "ReadyToDispatch" not in ALL_STATES  # D-05


def test_redress_override_needs_a_justification_and_never_mutates_the_handoff(
    client: TestClient, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin)
    run(client, "CMP-0001")
    before = admin.execute("SELECT payload FROM handoffs WHERE schema_name = 'draft'").fetchone()
    assert before is not None
    for blank in ("", "   ", "\n\t"):
        res = client.post(
            "/cases/CMP-0001/redress-override",
            headers=headers(client),
            json={"amount_gbp": "175.00", "justification": blank},
        )
        assert res.status_code == 422
    assert admin.execute("SELECT count(*) AS n FROM redress_overrides").fetchone()["n"] == 0  # type: ignore[index]
    res = client.post(
        "/cases/CMP-0001/redress-override",
        headers=headers(client, "lead", "lead.one"),
        json={"amount_gbp": "175.00", "justification": "Goodwill, agreed on the call."},
    )
    assert res.status_code == 200, res.text
    assert res.json()["effective_redress_gbp"] == 175.0
    assert "redress_above_150" in res.json()["review_reasons"]  # BR-02: strictly above 150
    exact = client.post(
        "/cases/CMP-0001/redress-override",
        headers=headers(client),
        json={"amount_gbp": "150.00", "justification": "Exactly at the trigger."},
    ).json()
    assert exact["effective_redress_gbp"] == 150.0
    assert "redress_above_150" not in exact["review_reasons"]  # BR-02: exactly 150 is not above 150
    assert "redress_above_150" not in review(client, "CMP-0001")["draft"]["review_reasons"]
    after = admin.execute("SELECT payload FROM handoffs WHERE schema_name = 'draft'").fetchone()
    assert after is not None and after["payload"] == before["payload"]
    row = admin.execute("SELECT reviewer_role FROM redress_overrides ORDER BY created_at LIMIT 1").fetchone()
    assert row is not None and row["reviewer_role"] == "lead"
    aud = admin.execute(
        "SELECT refs FROM audit_ledger WHERE event_type = 'redress_override' ORDER BY seq"
    ).fetchall()
    assert aud and aud[0]["refs"]["justification_ref"].startswith("JUS-")
    assert "Goodwill" not in str(aud)  # the audit trail carries a reference, not the text


def test_letter_edit_creates_a_new_version_and_is_sanitised(
    client: TestClient, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin)
    run(client, "CMP-0001")
    original = review(client, "CMP-0001")["draft"]["letter"]["versions"]
    assert [v["author_role"] for v in original] == ["draft-agent"]
    res = client.put(
        "/cases/CMP-0001/letter",
        headers=headers(client, "manager", "mgr.one"),
        json={"body": f"Dear customer {INJECTION}<img src=x onerror=alert(1)> thank you."},
    )
    assert res.status_code == 200 and res.json()["version_no"] == 2
    versions = review(client, "CMP-0001")["draft"]["letter"]["versions"]
    assert [v["version_no"] for v in versions] == [1, 2]
    assert versions[0]["body"] == original[0]["body"]  # the agent's version is never overwritten
    assert versions[1]["author_role"] == "manager"
    assert "<" not in versions[1]["body"] and "onerror" not in versions[1]["body"].split("img")[0]
    assert "script" not in versions[1]["body"].lower()
    assert (
        client.put("/cases/CMP-0001/letter", headers=headers(client), json={"body": "<b></b>"}).status_code
        == 422
    )


def test_request_retriage_reruns_and_keeps_the_prior_attempt(
    client: TestClient, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin)
    first = run(client, "CMP-0001")
    assert decide(client, "CMP-0001", "request_retriage", "").status_code == 422
    assert decide(client, "CMP-0001", "request_retriage", "   ").status_code == 422
    assert decide(client, "CMP-0001", "request_retriage").status_code == 422
    res = decide(client, "CMP-0001", "request_retriage", "Agent missed the context.")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["attempt_no"] == 2 and body["prior_run_id"] == first["run_id"]
    assert body["status"] == "PendingHumanReview"
    runs = admin.execute(
        "SELECT attempt_no, prior_run_id, retriage_reason_ref FROM pipeline_runs ORDER BY attempt_no"
    ).fetchall()
    assert len(runs) == 2 and str(runs[1]["prior_run_id"]) == first["run_id"]
    assert runs[1]["retriage_reason_ref"].startswith("RSN-")
    prior = admin.execute(
        "SELECT count(*) AS n FROM handoffs h JOIN agent_runs a USING (agent_run_id) WHERE a.run_id = %s",
        (first["run_id"],),
    ).fetchone()
    assert prior is not None and prior["n"] == 4


def test_escalate_is_terminal_and_blocks_a_later_approval(
    client: TestClient, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin)
    run(client, "CMP-0001")
    assert decide(client, "CMP-0001", "escalate_investigations").status_code == 422
    res = decide(client, "CMP-0001", "escalate_investigations", "Possible systemic issue.")
    assert res.status_code == 200 and res.json()["status"] == "Investigations"
    ack = client.post(
        "/cases/CMP-0001/acknowledge-reasons", headers=headers(client), json={"reasons": ["stp_not_eligible"]}
    )
    assert ack.status_code == 409
    assert decide(client, "CMP-0001", "approve_dispatch").status_code == 409
    assert admin.execute("SELECT count(*) AS n FROM dispatches").fetchone()["n"] == 0  # type: ignore[index]


def test_audit_failure_blocks_the_decision_and_changes_no_state(
    client: TestClient, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin)
    run(client, "CMP-0001")
    ack_all(client, "CMP-0001")
    faults(client).faults[("audit-logger", "review")] = "always"
    res = decide(client, "CMP-0001", "approve_dispatch")
    assert res.status_code == 503 and res.json() == {"error": "Internal error"}
    assert status_of(admin, "CMP-0001") == "PendingHumanReview"
    assert admin.execute("SELECT count(*) AS n FROM review_decisions").fetchone()["n"] == 0  # type: ignore[index]
    assert admin.execute("SELECT count(*) AS n FROM dispatches").fetchone()["n"] == 0  # type: ignore[index]
    n = admin.execute("SELECT count(*) AS n FROM mcp_call_log WHERE tool = 'notification-service'").fetchone()
    assert n is not None and n["n"] == 0
    exc = admin.execute("SELECT code FROM exception_queue").fetchall()
    assert [e["code"] for e in exc] == ["audit_write_failed"]  # AC-11: exception recorded


def test_notification_failure_keeps_review_state_and_retry_is_idempotent(
    client: TestClient, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin)
    run(client, "CMP-0001")
    ack_all(client, "CMP-0001")
    faults(client).faults[("notification-service", "send")] = "always"
    res = decide(client, "CMP-0001", "approve_dispatch")
    assert res.status_code == 502 and res.json() == {"error": "Dispatch failed"}
    assert status_of(admin, "CMP-0001") == "PendingHumanReview"
    rows = admin.execute("SELECT status FROM dispatches").fetchall()
    assert [r["status"] for r in rows] == ["failed"]
    faults(client).faults.clear()
    assert decide(client, "CMP-0001", "approve_dispatch").status_code == 200
    rows = admin.execute("SELECT status FROM dispatches").fetchall()
    assert [r["status"] for r in rows] == ["sent"]  # one row, no duplicate
    assert decide(client, "CMP-0001", "approve_dispatch").status_code == 409


def test_notification_service_refuses_non_review_callers_and_missing_decisions(
    conns: Conns, admin: psycopg.Connection[Any]
) -> None:
    from backend.app.notification import NotificationService
    from backend.app.tools import ToolError, ToolNotPermittedError

    add_complaint(admin)
    svc = NotificationService(conns[0])
    with pytest.raises(ToolNotPermittedError):
        svc.send(caller="triage-agent", run_id=None, complaint_id="CMP-0001", attempt_no=1,
                 decision_id="00000000-0000-0000-0000-000000000000")  # fmt: skip
    with pytest.raises(ToolError):
        svc.send(caller="review-service", run_id=None, complaint_id="CMP-0001", attempt_no=1,
                 decision_id="00000000-0000-0000-0000-000000000000")  # fmt: skip


# -- exceptions, alerts, KPIs, audit -----------------------------------------------------------------------
def test_exception_queue_return_to_review_never_dispatches(
    client: TestClient, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin)
    faults(client).faults[("context-broker-hybrid-query", "category_context")] = "always"
    out = run(client, "CMP-0001")
    assert out["status"] == "ExceptionQueue"
    items = client.get("/exceptions", headers=headers(client)).json()["items"]
    assert len(items) == 1 and items[0]["state"] == "open"
    assert decide(client, "CMP-0001", "approve_dispatch").status_code == 409
    res = client.post(f"/exceptions/{items[0]['exception_id']}/return-to-review", headers=headers(client))
    assert res.status_code == 200 and res.json()["status"] == "PendingHumanReview"
    assert status_of(admin, "CMP-0001") == "PendingHumanReview"
    again = client.post(f"/exceptions/{items[0]['exception_id']}/return-to-review", headers=headers(client))
    assert again.status_code == 409
    assert (
        decide(client, "CMP-0001", "approve_dispatch").status_code == 409
    )  # no valid Draft handoff: cannot dispatch
    assert admin.execute("SELECT count(*) AS n FROM dispatches").fetchone()["n"] == 0  # type: ignore[index]
    assert client.get("/exceptions", headers=headers(client)).json()["items"] == []


def test_alerts_are_derived_distinct_and_acknowledgeable_once(
    client: TestClient, admin: psycopg.Connection[Any]
) -> None:
    add_complaint(admin, "CMP-0001", text="My husband recently died. I was charged twice for the same fee.")
    add_complaint(admin, "CMP-0002", controls={"marker_list": "unavailable"})
    run(client, "CMP-0001")
    run(client, "CMP-0002")
    items = client.get("/alerts", headers=headers(client)).json()["items"]
    types = {(i["complaint_id"], i["alert_type"]) for i in items}
    assert ("CMP-0001", "vulnerable") in types
    assert ("CMP-0002", "vulnerability_undetermined") in types
    assert ("CMP-0002", "vulnerable") not in types  # unknown is its own alert, not "vulnerable"
    first = items[0]["alert_id"]
    assert client.post(f"/alerts/{first}/acknowledge", headers=headers(client)).status_code == 200
    assert client.post(f"/alerts/{first}/acknowledge", headers=headers(client)).status_code == 409
    assert all(i["alert_id"] != first for i in client.get("/alerts", headers=headers(client)).json()["items"])


def test_kpis_are_zero_on_an_empty_database_and_match_the_oracle(
    client: TestClient, admin: psycopg.Connection[Any]
) -> None:
    h = headers(client, "supervisor", "super.one")
    empty = client.get("/kpis", headers=h).json()["kpis"]
    assert {k: v["value"] for k, v in empty.items()} == {
        "total_active": 0, "in_flight": 0, "p1_breach_risk": 0, "avg_redress_gbp": 0.0, "stp_rate": 0.0,
    }  # fmt: skip
    assert all(v["definition_label"] == "DEMO" and v["definition"] for v in empty.values())
    for i in range(1, 5):
        add_complaint(admin, f"CMP-{i:04d}")
        run(client, f"CMP-{i:04d}")
    ack_all(client, "CMP-0001")
    assert decide(client, "CMP-0001", "approve_dispatch").status_code == 200
    assert decide(client, "CMP-0002", "escalate_investigations", "reason").status_code == 200
    got = client.get("/kpis", headers=h).json()["kpis"]
    active = admin.execute(
        "SELECT count(*) AS n FROM complaints WHERE status NOT IN ('Dispatched','Investigations')"
    ).fetchone()
    flight = admin.execute(
        "SELECT count(*) AS n FROM complaints "
        "WHERE status IN ('Received','Triaged','EvidenceCompiled','PolicyDetermined','Drafted')"
    ).fetchone()
    avg = admin.execute(
        "SELECT avg(redress_amount_gbp) AS v FROM complaints WHERE redress_amount_gbp > 0"
    ).fetchone()
    stp = admin.execute(
        "SELECT count(*) AS t, "
        "count(*) FILTER (WHERE payload #>> '{payload,stp,eligible}' = 'true') AS e "
        "FROM handoffs WHERE schema_name = 'draft'"
    ).fetchone()
    assert active is not None and flight is not None and avg is not None and stp is not None
    assert got["total_active"]["value"] == active["n"] == 2
    assert got["in_flight"]["value"] == flight["n"] == 0
    assert got["avg_redress_gbp"]["value"] == pytest.approx(float(avg["v"] or 0))
    assert got["stp_rate"]["value"] == pytest.approx(stp["e"] / stp["t"])


def test_audit_list_filters_and_verify(client: TestClient, admin: psycopg.Connection[Any]) -> None:
    add_complaint(admin, "CMP-0001")
    add_complaint(admin, "CMP-0002")
    run(client, "CMP-0001")
    run(client, "CMP-0002")
    h = headers(client, "supervisor", "super.one")
    one = client.get("/audit", headers=h, params={"complaint_id": "CMP-0001"}).json()["items"]
    assert one and all(i["complaint_id"] == "CMP-0001" for i in one)
    by_type = client.get("/audit", headers=h, params={"event_type": "draft_completed"}).json()["items"]
    assert len(by_type) == 2
    corr = one[0]["correlation_id"]
    assert all(
        i["correlation_id"] == corr
        for i in client.get("/audit", headers=h, params={"correlation_id": corr}).json()["items"]
    )
    call_ref = one[0]["refs"]["mcp_call_refs"][0] if one[0]["refs"]["mcp_call_refs"] else None
    if call_ref:
        assert client.get("/audit", headers=h, params={"call_ref": call_ref}).json()["items"]
    assert client.get("/audit", headers=h, params={"event_type": "x; DROP TABLE"}).status_code == 422
    verify = client.get("/audit/verify", headers=h).json()
    assert verify["ok"] is True and verify["checked"] >= 8 and verify["first_bad_seq"] is None
