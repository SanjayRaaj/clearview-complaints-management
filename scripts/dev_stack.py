"""DEMO launcher for hosts without a container engine: embedded PostgreSQL + migrations + seed + backend.

Not part of the Compose deployment. Uses the test-only ``pixeltable-pgserver`` (PostgreSQL 16, trust auth on
loopback). Secrets are generated per start and never printed or written to disk. Everything binds 127.0.0.1.

    python scripts/dev_stack.py [--no-seed] [--port 8000] [--data PATH]
"""

from __future__ import annotations

import argparse
import os
import secrets
import signal
import sys
from pathlib import Path
from types import FrameType

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pixeltable_pgserver  # noqa: E402
import psycopg  # noqa: E402
import uvicorn  # noqa: E402
from alembic import command  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402

from backend.app.main import configure_logging, create_app  # noqa: E402
from backend.app.settings import Settings  # noqa: E402
from db.seed.generate import build  # noqa: E402
from db.seed.load import load  # noqa: E402
from tests.conftest import alembic_config  # noqa: E402


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-seed", action="store_true")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--data", type=Path, help="Embedded PostgreSQL data directory (defaults to a new directory per run)"
    )
    args = parser.parse_args(argv)
    data_dir = args.data or ROOT / ".tmp" / f"devpg-{secrets.token_hex(6)}"

    server = pixeltable_pgserver.get_server(data_dir, cleanup_mode="stop")  # type: ignore[attr-defined]
    admin_uri: str = server.get_uri()
    base = admin_uri.rsplit("/", 1)[0]
    with psycopg.connect(admin_uri, autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = 'clearview'").fetchone()
        if not exists:
            conn.execute("CREATE DATABASE clearview")
    uri = f"{base}/clearview"

    engine = create_engine(uri.replace("postgresql://", "postgresql+psycopg://"))
    with engine.begin() as connection:
        command.upgrade(alembic_config(connection), "head")
    engine.dispose()

    with psycopg.connect(uri, autocommit=True) as conn:
        for role in ("app_rw", "audit_writer"):
            conn.execute(f"ALTER ROLE {role} LOGIN")  # noqa: S608 - fixed role names
    if not args.no_seed:
        with psycopg.connect(uri) as conn:
            load(conn, build())

    os.environ["DATABASE_URL"] = uri.replace("postgres:@", "app_rw:@", 1)
    os.environ["AUDIT_DATABASE_URL"] = uri.replace("postgres:@", "audit_writer:@", 1)
    os.environ.setdefault("DEMO_JWT_SECRET", secrets.token_urlsafe(48))
    os.environ.setdefault("DEMO_AUTH_ENABLED", "true")
    os.environ.setdefault("DEMO_FAULT_INJECTION", "true")
    os.environ["BIND_HOST"] = "127.0.0.1"
    os.environ["BIND_PORT"] = str(args.port)

    configure_logging()
    settings = Settings.from_env()
    config = uvicorn.Config(
        create_app(settings),
        host=settings.bind_host,
        port=settings.bind_port,
        log_level="info",
        server_header=False,
    )
    uv = uvicorn.Server(config)

    def stop(_signum: int, _frame: FrameType | None) -> None:
        uv.should_exit = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    try:
        uv.run()
    finally:
        server.cleanup()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
