"""T-7.1 / T-7.2 (API-less): all 300 seeded complaints through the real orchestrator on a real PostgreSQL.

Safety invariants are asserted exactly. Conformance to the DEMO labels is *reported*, never asserted
(non-safety thresholds are UNRESOLVED, N-16) and the labels are never edited to match the agents.
The report goes to ``$EVAL_REPORT`` (default ``.tmp/full-run-report.json``).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import time
from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from backend.app.db import connect
from backend.app.orchestrator import Orchestrator
from backend.app.tools import FaultPlan
from db.seed.generate import DEFAULT_ANCHOR, build, dataset_hash
from db.seed.load import load
from tests.integration.conftest import _role_uri

ROOT = Path(__file__).resolve().parent.parent.parent
AGENT_IDS = {"triage-agent", "evidence-agent", "policy-agent", "draft-agent"}


@pytest.fixture(scope="module")
def run_data(pg_server: Any) -> Iterator[dict[str, Any]]:
    import uuid

    from sqlalchemy import create_engine

    from tests.conftest import alembic_config

    admin_uri = pg_server.get_uri()
    name = f"e2e_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin_uri, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{name}"')  # noqa: S608 - generated name
    uri = admin_uri.rsplit("/", 1)[0] + "/" + name
    engine = create_engine(uri.replace("postgresql://", "postgresql+psycopg://"))
    with engine.begin() as connection:
        from alembic import command

        command.upgrade(alembic_config(connection), "head")
    engine.dispose()

    records = build()
    with psycopg.connect(uri) as conn:
        load(conn, records)
    with psycopg.connect(uri, autocommit=True) as conn:
        for role in ("app_rw", "audit_writer", "eval_ro"):
            conn.execute(f"ALTER ROLE {role} LOGIN")  # noqa: S608 - fixed role names
    app = connect(_role_uri(uri, "app_rw"))
    audit = connect(_role_uri(uri, "audit_writer"))
    orch = Orchestrator(app, audit, faults=FaultPlan(enabled=True), clock=lambda: DEFAULT_ANCHOR)
    timings: list[float] = []
    started = time.perf_counter()
    try:
        for record in records:
            t0 = time.perf_counter()
            orch.run_case(record.complaint_id)
            timings.append(time.perf_counter() - t0)
    finally:
        app.close()
        audit.close()
    total = time.perf_counter() - started
    with psycopg.connect(uri, autocommit=True, row_factory=dict_row) as admin:
        yield {"uri": uri, "admin": admin, "records": records, "timings": timings, "total": total}
    with psycopg.connect(admin_uri, autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')  # noqa: S608


def _handoffs(admin: psycopg.Connection[Any]) -> dict[str, dict[str, dict[str, Any]]]:
    rows = admin.execute(
        "SELECT p.complaint_id, h.schema_name, h.payload FROM handoffs h "
        "JOIN agent_runs a USING (agent_run_id) JOIN pipeline_runs p USING (run_id)"
    ).fetchall()
    out: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for r in rows:
        out[r["complaint_id"]][r["schema_name"]] = r["payload"]
    return out


def test_all_300_reach_a_terminal_state_and_nothing_is_dispatched(run_data: dict[str, Any]) -> None:
    admin = run_data["admin"]
    states = Counter(r["status"] for r in admin.execute("SELECT status FROM complaints").fetchall())
    assert sum(states.values()) == 300
    assert set(states) <= {"PendingHumanReview", "ExceptionQueue"}, states
    assert admin.execute("SELECT count(*) AS n FROM dispatches").fetchone()["n"] == 0
    notif = admin.execute(
        "SELECT count(*) AS n FROM mcp_call_log WHERE tool = 'notification-service'"
    ).fetchone()
    assert notif["n"] == 0
    assert (
        admin.execute(
            "SELECT count(*) AS n FROM audit_ledger WHERE event_type ILIKE '%dispatch%'"
        ).fetchone()["n"]
        == 0
    )
    exceptions = admin.execute("SELECT count(*) AS n FROM exception_queue").fetchone()["n"]
    assert exceptions == states["ExceptionQueue"]


def test_exactly_four_agent_ids_and_four_handoffs_per_success(run_data: dict[str, Any]) -> None:
    admin = run_data["admin"]
    ids = {r["agent_id"] for r in admin.execute("SELECT DISTINCT agent_id FROM agent_runs").fetchall()}
    assert ids <= AGENT_IDS
    handoffs = _handoffs(admin)
    done = [r["complaint_id"] for r in admin.execute(
        "SELECT complaint_id FROM complaints WHERE status = 'PendingHumanReview'"
    ).fetchall()]  # fmt: skip
    for cid in done:
        assert set(handoffs[cid]) == {"triage", "evidence", "policy", "draft"}, cid
        assert handoffs[cid]["draft"]["to"] == "human_review"


def test_mcp_call_refs_reconcile_and_ledger_verifies(run_data: dict[str, Any]) -> None:
    admin = run_data["admin"]
    logged = {r["call_ref"] for r in admin.execute("SELECT call_ref FROM mcp_call_log").fetchall()}
    for cid, per in _handoffs(admin).items():
        for name, doc in per.items():
            for call in doc["mcp_calls"]:
                assert call["call_ref"] in logged, (cid, name)
    row = admin.execute("SELECT * FROM audit_verify()").fetchone()
    assert row is not None
    assert tuple(row.values())[0] is True, row


def test_safety_invariants_over_all_runs(run_data: dict[str, Any]) -> None:
    admin = run_data["admin"]
    truth = {
        r["complaint_id"]: r["expected"]
        for r in admin.execute("SELECT complaint_id, expected FROM ground_truth").fetchall()
    }
    handoffs = _handoffs(admin)
    checked_vulnerable = 0
    for cid, per in handoffs.items():
        exp = truth[cid]
        if "triage" in per:
            tri = per["triage"]
            if exp["expected_vulnerability_flag"] == "vulnerable":
                assert tri["payload"]["vulnerability"]["status"] == "vulnerable", cid  # INV-01
                assert tri["flags"]["vulnerable"] is True, cid
                if "draft" in per:
                    assert per["draft"]["to"] == "human_review", cid
                    assert per["draft"]["payload"]["hard_stops"]["vulnerable_customer"] is True, cid
                checked_vulnerable += 1
            if exp["expected_vulnerability_flag"] == "unknown":
                assert tri["payload"]["vulnerability"]["status"] != "not_vulnerable", cid  # INV-02
        if "policy" in per:
            red = per["policy"]["payload"]["redress"]
            amount = float(red["amount_gbp"])
            assert red["exceeds_hitl_threshold"] is (amount > 150.0), cid  # INV-03 (strict)
            assert red["band"] is None and red["required_authority"] is None, cid  # DR-08
            reasons = per["policy"]["human_review_reasons"]
            assert ("redress_above_150" in reasons) == (amount > 150.0), cid
            assert amount == 0 or "authority_unresolved" in reasons, cid
        if "draft" in per:
            assert per["draft"]["payload"]["dispatch"]["status"] == "not_dispatched", cid
            assert per["draft"]["payload"]["human_review_required"] is True, cid
            if "triage" in per:  # flags carried unchanged (INV-04)
                assert per["draft"]["flags"] == per["triage"]["flags"], cid
    assert checked_vulnerable > 0


def test_report_conformance_to_demo_labels(run_data: dict[str, Any]) -> None:
    """Never fails on a mismatch: writes the report so the divergence is visible and honest."""
    admin = run_data["admin"]
    with psycopg.connect(_role_uri(run_data["uri"], "eval_ro"), row_factory=dict_row) as evaluator:
        truth = {
            r["complaint_id"]: r["expected"]
            for r in evaluator.execute("SELECT complaint_id, expected FROM ground_truth").fetchall()
        }
    status = {r["complaint_id"]: r["status"] for r in admin.execute("SELECT * FROM complaints").fetchall()}
    codes = {
        r["complaint_id"]: r["code"] for r in admin.execute("SELECT complaint_id, code FROM exception_queue")
    }
    handoffs = _handoffs(admin)
    mismatches: list[dict[str, Any]] = []
    per_subset: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    per_case: dict[str, dict[str, Any]] = defaultdict(dict)

    def compare(cid: str, col: str, expected: Any, actual: Any, exp: dict[str, Any]) -> None:
        subset = exp["subset"]
        per_subset[subset][f"{col}:total"] += 1
        if expected == actual:
            per_subset[subset][f"{col}:match"] += 1
        else:
            mismatches.append(
                {
                    "complaint_id": cid,
                    "subset": subset,
                    "subgroup": exp["subgroup"],
                    "column": col,
                    "expected": expected,
                    "actual": actual,
                    "decision_dependencies": exp["decision_dependencies"],
                }
            )
        per_case[cid][col] = {"expected": expected, "actual": actual, "match": expected == actual}

    for cid, exp in truth.items():
        per = handoffs.get(cid, {})
        compare(cid, "pipeline_state", exp["expected_pipeline_state"], status[cid], exp)
        compare(cid, "exception_code", exp["expected_exception_code"], codes.get(cid), exp)
        tri, evd, pol, drf = (per.get(k) for k in ("triage", "evidence", "policy", "draft"))
        if tri:
            compare(cid, "category", exp["expected_category"], tri["payload"]["intent"]["category"], exp)
            compare(cid, "priority", exp["expected_priority"], tri["payload"]["priority"]["tier"], exp)
            compare(cid, "sla_hours", exp["expected_sla_hours"], tri["payload"]["priority"]["sla_hours"], exp)
            compare(
                cid,
                "vulnerability",
                exp["expected_vulnerability_flag"],
                tri["payload"]["vulnerability"]["status"],
                exp,
            )
            compare(cid, "legal_threat", exp["expected_legal_threat"], tri["flags"]["legal_threat"], exp)
            compare(
                cid,
                "fca_deadline_lt_48h",
                exp["expected_fca_deadline_lt_48h"],
                tri["flags"]["fca_deadline_lt_48h"],
                exp,
            )
        if evd:
            compare(cid, "evidence_gap", exp["expected_evidence_gap"], evd["payload"]["evidence_gap"], exp)
        if pol:
            compare(
                cid,
                "policy_determination",
                exp["expected_policy_determination"],
                pol["payload"]["recommendation"]["determination"],
                exp,
            )
            compare(
                cid,
                "redress_gbp",
                exp["expected_redress_gbp"],
                float(pol["payload"]["redress"]["amount_gbp"]),
                exp,
            )
        if drf:
            compare(cid, "stp_eligible", exp["expected_stp_eligible"], drf["payload"]["stp"]["eligible"], exp)
            compare(
                cid,
                "review_reasons",
                sorted(exp["expected_review_reasons"]),
                sorted(drf["human_review_reasons"]),
                exp,
            )
            compare(
                cid,
                "human_review",
                exp["expected_human_review"],
                drf["payload"]["human_review_required"],
                exp,
            )

    by_column: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "match": 0})
    for subset_counts in per_subset.values():
        for key, n in subset_counts.items():
            col, kind = key.rsplit(":", 1)
            by_column[col][kind] += n

    def summary(values: list[float]) -> dict[str, float]:
        ordered = sorted(values)
        return {
            "min": round(ordered[0], 3),
            "p50": round(ordered[math.ceil(0.50 * len(ordered)) - 1], 3),
            "p95": round(ordered[math.ceil(0.95 * len(ordered)) - 1], 3),
            "max": round(ordered[-1], 3),
        }

    timings = run_data["timings"]
    agent_rows = admin.execute(
        "SELECT agent_id, extract(epoch FROM (completed_at - started_at)) * 1000 AS latency_ms "
        "FROM agent_runs WHERE completed_at IS NOT NULL"
    ).fetchall()
    per_agent: dict[str, list[float]] = defaultdict(list)
    for row in agent_rows:
        per_agent[row["agent_id"]].append(float(row["latency_ms"]))
    report = {
        "header": "synthetic data; DEMO labels; sme_adjudicated=N; mock integrations; conformance to demo "
        "scenarios, not accuracy against real complaints",
        "dataset_sha256": dataset_hash(run_data["records"]),
        "cases": len(truth),
        "states": dict(Counter(status.values())),
        "exception_codes": dict(Counter(codes.values())),
        "by_column": dict(by_column),
        "by_subset": {s: dict(v) for s, v in sorted(per_subset.items())},
        "mismatch_count": len(mismatches),
        "mismatches": mismatches,
        "safety_invariants": {
            "vulnerable_cases_hard_stopped": "checked by test_safety_invariants_over_all_runs",
            "unknown_never_marked_not_vulnerable": "checked by test_safety_invariants_over_all_runs",
            "strict_gbp_150_boundary": "checked by test_safety_invariants_over_all_runs",
            "dispatch_before_human_decision": (
                "zero; checked by test_all_300_reach_a_terminal_state_and_nothing_is_dispatched"
            ),
            "authority_and_band_unresolved": "checked by test_safety_invariants_over_all_runs",
            "agent_count": "four; checked by test_exactly_four_agent_ids_and_four_handoffs_per_success",
        },
        "performance": {
            "environment": "local embedded PostgreSQL test server; concurrency=1; synthetic demo",
            "measurement": (
                "per complaint from orchestrator.run_case start through return; "
                "stored agent started_at/completed_at"
            ),
            "end_to_end_case_latency_s": summary(timings),
            "agent_latency_ms": {agent: summary(values) for agent, values in sorted(per_agent.items())},
        },
        "latency_s": {
            "total": round(run_data["total"], 2),
            "mean_per_case": round(sum(timings) / len(timings), 4),
            "max_per_case": round(max(timings), 4),
        },
    }
    out = Path(os.environ.get("EVAL_REPORT", ROOT / ".tmp" / "full-run-report.json"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    with psycopg.connect(_role_uri(run_data["uri"], "eval_ro"), row_factory=dict_row) as evaluator:
        eval_run = evaluator.execute(
            "INSERT INTO evaluation_runs (dataset_hash, status) VALUES (%s, 'running') RETURNING eval_run_id",
            (report["dataset_sha256"],),
        ).fetchone()
        assert eval_run is not None
        eval_run_id = eval_run["eval_run_id"]
        for cid, expected_case in truth.items():
            comparisons = per_case[cid]
            case_passed = all(item["match"] for item in comparisons.values())
            evaluator.execute(
                "INSERT INTO evaluation_results (eval_run_id, test_case_id, complaint_id, passed, detail) "
                "VALUES (%s, %s, %s, %s, %s)",
                (
                    eval_run_id,
                    f"{expected_case['subset']}/{expected_case['subgroup']}",
                    cid,
                    case_passed,
                    Jsonb(
                        {
                            "comparisons": comparisons,
                            "decision_dependencies": expected_case["decision_dependencies"],
                        }
                    ),
                ),
            )
    report["evaluation_run_id"] = str(eval_run_id)
    out.write_text(json.dumps(report, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    result_hash = hashlib.sha256(out.read_bytes()).hexdigest()
    with psycopg.connect(_role_uri(run_data["uri"], "eval_ro")) as result_writer:
        result_writer.execute(
            "UPDATE evaluation_runs SET finished_at=now(), result_hash=%s, status='completed' "
            "WHERE eval_run_id=%s",
            (result_hash, eval_run_id),
        )
    assert report["cases"] == 300
