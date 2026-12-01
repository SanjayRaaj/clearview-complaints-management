"""T-1.5 / T-1.6 acceptance against a real PostgreSQL."""

from __future__ import annotations

import psycopg
import pytest
from alembic import command
from psycopg import errors
from sqlalchemy import create_engine

from tests.conftest import alembic_config

pytestmark = pytest.mark.db


def _cx(uri: str) -> psycopg.Connection:
    return psycopg.connect(uri, autocommit=True)


def _complaint(conn: psycopg.Connection, cid: str = "CMP-0001") -> None:
    conn.execute(
        "INSERT INTO complaints (complaint_id, channel, received_at, complaint_text) "
        "VALUES (%s, 'Email', now(), 'synthetic text')",
        (cid,),
    )


def test_round_trip_upgrade_downgrade_upgrade(fresh_db: str) -> None:
    engine = create_engine(fresh_db.replace("postgresql://", "postgresql+psycopg://"))
    with engine.begin() as c:
        cfg = alembic_config(c)
        command.upgrade(cfg, "head")
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "head")
    engine.dispose()
    with _cx(fresh_db) as conn:
        n = conn.execute(
            "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' "
            "AND table_name <> 'alembic_version'"
        ).fetchone()
    assert n is not None and n[0] == 22


def test_agent_id_check_rejects_fifth_agent(migrated_db: str) -> None:
    with _cx(migrated_db) as conn:
        _complaint(conn)
        run = conn.execute(
            "INSERT INTO pipeline_runs (complaint_id, attempt_no, status) "
            "VALUES ('CMP-0001', 1, 'running') RETURNING run_id"
        ).fetchone()
        assert run is not None
        for ok in ("triage-agent", "evidence-agent", "policy-agent", "draft-agent"):
            conn.execute(
                "INSERT INTO agent_runs (run_id, agent_id, status) VALUES (%s, %s, 'pending')",
                (run[0], ok),
            )
        with pytest.raises(errors.CheckViolation):
            conn.execute(
                "INSERT INTO agent_runs (run_id, agent_id, status) "
                "VALUES (%s, 'orchestrator-agent', 'pending')",
                (run[0],),
            )


@pytest.mark.parametrize("bad", [None, "", "   ", "\t\n"])
def test_redress_override_justification_required(migrated_db: str, bad: str | None) -> None:
    with _cx(migrated_db) as conn:
        _complaint(conn)
        sql = (
            "INSERT INTO redress_overrides (complaint_id, amount_before_gbp, amount_after_gbp, "
            "justification, reviewer_role, reviewer_subject) "
            "VALUES ('CMP-0001', 100, 120, %s, 'lead', 'demo-user')"
        )
        with pytest.raises((errors.CheckViolation, errors.NotNullViolation)):
            conn.execute(sql, (bad,))
        conn.execute(sql, ("customer evidence reviewed",))


def test_dispatch_unique_per_attempt(migrated_db: str) -> None:
    with _cx(migrated_db) as conn:
        _complaint(conn)
        d = conn.execute(
            "INSERT INTO review_decisions (complaint_id, pathway, reviewer_role, reviewer_subject) "
            "VALUES ('CMP-0001','approve_dispatch','analyst','demo') RETURNING decision_id"
        ).fetchone()
        assert d is not None
        sql = (
            "INSERT INTO dispatches (complaint_id, attempt_no, decision_id, status) "
            "VALUES ('CMP-0001', 1, %s, 'recorded')"
        )
        conn.execute(sql, (d[0],))
        with pytest.raises(errors.UniqueViolation):
            conn.execute(sql, (d[0],))


def test_non_synthetic_and_bad_ids_rejected(migrated_db: str) -> None:
    with _cx(migrated_db) as conn:
        with pytest.raises(errors.CheckViolation):
            conn.execute(
                "INSERT INTO complaints (complaint_id, channel, received_at, complaint_text, "
                "data_classification) VALUES ('CMP-0002','Email',now(),'x','real')"
            )
        with pytest.raises(errors.CheckViolation):
            conn.execute(
                "INSERT INTO complaints (complaint_id, channel, received_at, complaint_text) "
                "VALUES ('BAD-1','Email',now(),'x')"
            )


def test_vulnerable_status_requires_flag(migrated_db: str) -> None:
    with _cx(migrated_db) as conn, pytest.raises(errors.CheckViolation):
        conn.execute(
            "INSERT INTO complaints (complaint_id, channel, received_at, complaint_text, "
            "vulnerability_status, flag_vulnerable) "
            "VALUES ('CMP-0003','Email',now(),'x','vulnerable',false)"
        )


def test_filter_indexes_exist_and_are_used(migrated_db: str) -> None:
    with _cx(migrated_db) as conn:
        for i in range(1, 301):
            conn.execute(
                "INSERT INTO complaints (complaint_id, channel, received_at, complaint_text, status, "
                "priority, sentiment_band, vulnerability_status, flag_vulnerable) VALUES "
                "(%s, 'Email', now() - make_interval(mins => %s), 't', %s, %s, %s, %s, %s)",
                (
                    f"CMP-{i:04d}",
                    i,
                    "PendingHumanReview" if i % 3 else "Received",
                    ("P1", "P2", "P3")[i % 3],
                    ("negative", "neutral", "positive")[i % 3],
                    "not_vulnerable" if i % 10 else "vulnerable",
                    i % 10 == 0,
                ),
            )
        conn.execute("ANALYZE complaints")
        conn.execute("SET enable_seqscan = off")  # 300 rows: planner would otherwise prefer a scan
        for where in (
            "status = 'Received'",
            "priority = 'P1'",
            "channel = 'Email'",
            "sentiment_band = 'negative'",
            "vulnerability_status = 'vulnerable'",
            "status = 'Received' ORDER BY received_at",
        ):
            plan = "\n".join(r[0] for r in conn.execute(f"EXPLAIN SELECT * FROM complaints WHERE {where}"))
            assert "Index" in plan or "Bitmap" in plan, (where, plan)


def test_audit_ledger_chain_and_verify(migrated_db: str) -> None:
    with _cx(migrated_db) as conn:
        for i in range(3):
            conn.execute(
                "INSERT INTO audit_ledger (actor, event_type, refs) VALUES ('triage-agent', 'x', %s)",
                (f'{{"i": {i}}}',),
            )
        rows = conn.execute("SELECT seq, prev_hash, hash FROM audit_ledger ORDER BY seq").fetchall()
        assert [r[0] for r in rows] == [1, 2, 3]
        assert rows[0][1] == "0" * 64
        assert rows[1][1] == rows[0][2] and rows[2][1] == rows[1][2]
        assert len({r[2] for r in rows}) == 3
        assert conn.execute("SELECT ok, checked FROM audit_verify()").fetchone() == (True, 3)


def test_audit_ledger_rejects_client_supplied_chain_values(migrated_db: str) -> None:
    with _cx(migrated_db) as conn:
        conn.execute(
            "INSERT INTO audit_ledger (seq, actor, event_type, hash, prev_hash) "
            "VALUES (999, 'a', 'e', repeat('a',64), repeat('b',64))"
        )
        row = conn.execute("SELECT seq, hash FROM audit_ledger").fetchone()
        assert row is not None and row[0] == 1 and row[1] != "a" * 64


def test_audit_ledger_immutable_for_every_role(migrated_db: str) -> None:
    with _cx(migrated_db) as conn:
        conn.execute("INSERT INTO audit_ledger (actor, event_type) VALUES ('a','e')")
        for stmt in (
            "UPDATE audit_ledger SET note = 'x'",
            "DELETE FROM audit_ledger",
            "TRUNCATE audit_ledger",
        ):
            with pytest.raises(errors.IntegrityConstraintViolation):
                conn.execute(stmt)  # superuser: trigger blocks it
        for role in ("app_rw", "audit_writer"):
            conn.execute(f"SET ROLE {role}")
            for stmt in ("UPDATE audit_ledger SET note = 'x'", "DELETE FROM audit_ledger"):
                with pytest.raises((errors.InsufficientPrivilege, errors.IntegrityConstraintViolation)):
                    conn.execute(stmt)
            conn.execute("RESET ROLE")


def test_only_audit_writer_can_append(migrated_db: str) -> None:
    with _cx(migrated_db) as conn:
        conn.execute("SET ROLE app_rw")
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("INSERT INTO audit_ledger (actor, event_type) VALUES ('a','e')")
        conn.execute("RESET ROLE")
        conn.execute("SET ROLE audit_writer")
        conn.execute("INSERT INTO audit_ledger (actor, event_type) VALUES ('a','e')")
        conn.execute("RESET ROLE")


def test_tamper_detected_with_first_broken_record(migrated_db: str) -> None:
    with _cx(migrated_db) as conn:
        for i in range(4):
            conn.execute("INSERT INTO audit_ledger (actor, event_type) VALUES ('a', %s)", (f"e{i}",))
        conn.execute("ALTER TABLE audit_ledger DISABLE TRIGGER audit_ledger_no_update_delete")
        conn.execute("UPDATE audit_ledger SET note = 'tampered' WHERE seq = 3")
        conn.execute("ALTER TABLE audit_ledger ENABLE TRIGGER audit_ledger_no_update_delete")
        assert conn.execute("SELECT ok, checked, first_bad_seq FROM audit_verify()").fetchone() == (
            False,
            2,
            3,
        )


def test_app_role_cannot_read_ground_truth(migrated_db: str) -> None:
    with _cx(migrated_db) as conn:
        conn.execute("SET ROLE app_rw")
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("SELECT * FROM ground_truth")
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("SELECT * FROM evaluation_results")
        conn.execute("RESET ROLE")
        conn.execute("SET ROLE eval_ro")
        conn.execute("SELECT * FROM ground_truth")
        conn.execute("RESET ROLE")
