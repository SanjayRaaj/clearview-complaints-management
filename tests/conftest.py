"""Shared fixtures. DB tests use an embedded PostgreSQL (test-only dependency, no Docker needed)."""

from __future__ import annotations

import shutil
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parent.parent
TMP = ROOT / ".tmp"


def alembic_config(connection: object) -> Config:
    cfg = Config(str(ROOT / "db" / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "db" / "migrations"))
    cfg.attributes["connection"] = connection
    return cfg


@pytest.fixture(scope="session")
def pg_server() -> Iterator[object]:
    import pixeltable_pgserver

    data_dir = TMP / f"pgtest-{uuid.uuid4().hex[:8]}"
    data_dir.parent.mkdir(parents=True, exist_ok=True)
    server = pixeltable_pgserver.get_server(data_dir, cleanup_mode="stop")  # type: ignore[attr-defined]
    try:
        yield server
    finally:
        server.cleanup()
        shutil.rmtree(data_dir, ignore_errors=True)


@pytest.fixture
def admin_uri(pg_server: object) -> str:
    return pg_server.get_uri()  # type: ignore[attr-defined,no-any-return]


@pytest.fixture
def fresh_db(admin_uri: str) -> Iterator[str]:
    """A throw-away database; returns its URI (superuser)."""
    name = f"t_{uuid.uuid4().hex[:10]}"
    with psycopg.connect(admin_uri, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{name}"')  # noqa: S608
    uri = admin_uri.rsplit("/", 1)[0] + "/" + name
    try:
        yield uri
    finally:
        with psycopg.connect(admin_uri, autocommit=True) as conn:
            conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')  # noqa: S608


@pytest.fixture
def migrated_db(fresh_db: str) -> str:
    from sqlalchemy import create_engine

    engine = create_engine(fresh_db.replace("postgresql://", "postgresql+psycopg://"))
    with engine.begin() as connection:
        command.upgrade(alembic_config(connection), "head")
    engine.dispose()
    return fresh_db
