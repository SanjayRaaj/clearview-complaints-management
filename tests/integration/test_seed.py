"""Seed loader against a real PostgreSQL: idempotency, role separation (INV-10), index use."""

from __future__ import annotations

from typing import Any

import psycopg
import pytest

from db.seed.generate import build
from db.seed.load import load
from tests.integration.conftest import _role_uri


@pytest.fixture
def seeded(migrated_db: str) -> str:
    records = build()
    with psycopg.connect(migrated_db) as conn:
        load(conn, records)
    return migrated_db


def _count(conn: psycopg.Connection[Any], table: str) -> int:
    row = conn.execute(f"SELECT count(*) FROM {table}").fetchone()  # noqa: S608 - fixed table names
    assert row is not None
    return int(row[0])


def test_load_creates_300_and_is_idempotent(seeded: str) -> None:
    with psycopg.connect(seeded) as conn:
        before = (
            _count(conn, "complaints"),
            _count(conn, "ground_truth"),
            _count(conn, "src_t24"),
            _count(conn, "src_cams"),
            _count(conn, "src_crm"),
            _count(conn, "src_verint"),
            _count(conn, "demo_knowledge"),
        )
        assert before[0] == 300
        assert before[1] == 300
        load(conn, build())
        after = (
            _count(conn, "complaints"),
            _count(conn, "ground_truth"),
            _count(conn, "src_t24"),
            _count(conn, "src_cams"),
            _count(conn, "src_crm"),
            _count(conn, "src_verint"),
            _count(conn, "demo_knowledge"),
        )
    assert after == before


def test_all_complaints_start_received_with_no_flags(seeded: str) -> None:
    with psycopg.connect(seeded) as conn:
        statuses = conn.execute("SELECT DISTINCT status FROM complaints").fetchall()
        assert statuses == [("Received",)]
        row = conn.execute("SELECT count(*) FROM complaints WHERE priority IS NOT NULL").fetchone()
        assert row == (0,)


def test_app_rw_cannot_read_ground_truth_but_eval_ro_can(seeded: str) -> None:
    with psycopg.connect(seeded, autocommit=True) as admin:
        for role in ("app_rw", "eval_ro"):
            admin.execute(f"ALTER ROLE {role} LOGIN")  # noqa: S608 - fixed role names
    with psycopg.connect(_role_uri(seeded, "app_rw"), autocommit=True) as app:
        assert _count(app, "complaints") == 300
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            app.execute("SELECT count(*) FROM ground_truth")
    with psycopg.connect(_role_uri(seeded, "eval_ro"), autocommit=True) as ev:
        assert _count(ev, "ground_truth") == 300


def test_ground_truth_carries_label_version(seeded: str) -> None:
    with psycopg.connect(seeded) as conn:
        rows = conn.execute("SELECT DISTINCT label_version FROM ground_truth").fetchall()
        assert rows == [("demo-0.1.0",)]
        row = conn.execute(
            "SELECT count(*) FROM ground_truth WHERE expected->>'label_status' = 'DEMO'"
        ).fetchone()
        assert row == (300,)


def test_filter_queries_use_indexes(seeded: str) -> None:
    with psycopg.connect(seeded, autocommit=True) as conn:
        conn.execute("ANALYZE complaints")
        conn.execute("SET enable_seqscan = off")
        plan = "\n".join(
            r[0] for r in conn.execute("EXPLAIN SELECT * FROM complaints WHERE status = %s", ("Received",))
        )
        assert "ix_complaints_status" in plan
        plan = "\n".join(
            r[0] for r in conn.execute("EXPLAIN SELECT * FROM complaints WHERE channel = %s", ("Email",))
        )
        assert "ix_complaints_channel" in plan
