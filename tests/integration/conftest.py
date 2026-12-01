"""Integration fixtures: real PostgreSQL, real roles (app_rw / audit_writer), synthetic complaints."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from psycopg.types.json import Jsonb

from backend.app.db import connect
from backend.app.orchestrator import Orchestrator

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
CLEAN = "I was charged twice for the same fee on my account."


def _role_uri(db_uri: str, role: str) -> str:
    # The embedded server trusts local TCP; roles are NOLOGIN until enabled here (test only).
    return db_uri.replace("postgres:@", f"{role}:@", 1)


@pytest.fixture
def conns(migrated_db: str) -> Iterator[tuple[psycopg.Connection[Any], psycopg.Connection[Any]]]:
    with psycopg.connect(migrated_db, autocommit=True) as admin:
        for role in ("app_rw", "audit_writer"):
            admin.execute(f"ALTER ROLE {role} LOGIN")  # noqa: S608 - fixed role names
    app = connect(_role_uri(migrated_db, "app_rw"))
    audit = connect(_role_uri(migrated_db, "audit_writer"))
    try:
        yield app, audit
    finally:
        app.close()
        audit.close()


@pytest.fixture
def admin(migrated_db: str) -> Iterator[psycopg.Connection[Any]]:
    with psycopg.connect(migrated_db, autocommit=True, row_factory=psycopg.rows.dict_row) as conn:
        yield conn


@pytest.fixture
def orch(conns: tuple[psycopg.Connection[Any], psycopg.Connection[Any]]) -> Orchestrator:
    return Orchestrator(conns[0], conns[1], clock=lambda: NOW)


def add_complaint(
    admin: psycopg.Connection[Any],
    complaint_id: str = "CMP-0001",
    text: str = CLEAN,
    channel: str = "Email",
    controls: dict[str, Any] | None = None,
    sources: tuple[str, ...] = (
        "t24_transactions",
        "cams_card_disputes",
        "crm_case_history",
        "call_transcripts",
    ),
    received_at: datetime | None = None,
) -> str:
    received = received_at or NOW - timedelta(days=1)
    admin.execute(
        "INSERT INTO complaints (complaint_id, channel, received_at, complaint_text, demo_controls) "
        "VALUES (%s, %s, %s, %s, %s)",
        (complaint_id, channel, received, text, Jsonb(controls or {})),
    )
    n = uuid.uuid4().hex[:6]
    if "t24_transactions" in sources:
        admin.execute(
            "INSERT INTO src_t24 (complaint_id, record_ref, txn_at, txn_type, amount_gbp) "
            "VALUES (%s, %s, %s, 'fee', 12.50)",
            (complaint_id, f"T24-{n}", received - timedelta(days=3)),
        )
    if "cams_card_disputes" in sources:
        admin.execute(
            "INSERT INTO src_cams (complaint_id, record_ref, opened_at, case_category) "
            "VALUES (%s, %s, %s, 'dispute')",
            (complaint_id, f"CAMS-{n}", received - timedelta(days=2)),
        )
    if "crm_case_history" in sources:
        admin.execute(
            "INSERT INTO src_crm (complaint_id, record_ref, contact_at, summary) "
            "VALUES (%s, %s, %s, 'contact')",
            (complaint_id, f"CRM-{n}", received - timedelta(days=2)),
        )
    if "call_transcripts" in sources:
        admin.execute(
            "INSERT INTO src_verint (complaint_id, record_ref, call_at, duration_s, transcript_summary) "
            "VALUES (%s, %s, %s, 60, 'call')",
            (complaint_id, f"VER-{n}", received - timedelta(days=2)),
        )
    return complaint_id
