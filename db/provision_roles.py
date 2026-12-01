"""Set login passwords for the four database roles from the environment (T-1.6).

Run once after the roles exist (after ``migrate``), as a database administrator:
    ADMIN_DATABASE_URL=postgresql://... DB_APP_RW_PASSWORD=... python db/provision_roles.py

Passwords are read from environment variables only and are never printed or logged.
"""

from __future__ import annotations

import os
import sys

import psycopg
from psycopg import sql

ROLE_ENV = {
    "migrator": "DB_MIGRATOR_PASSWORD",
    "app_rw": "DB_APP_RW_PASSWORD",
    "audit_writer": "DB_AUDIT_WRITER_PASSWORD",
    "eval_ro": "DB_EVAL_RO_PASSWORD",
}
MIN_LENGTH = 16


def main() -> int:
    admin_url = os.environ.get("ADMIN_DATABASE_URL")
    if not admin_url:
        print("ADMIN_DATABASE_URL is not set")
        return 2
    missing = [env for env in ROLE_ENV.values() if not os.environ.get(env)]
    if missing:
        print("missing environment variables: " + ", ".join(missing))
        return 2
    weak = [env for env in ROLE_ENV.values() if len(os.environ[env]) < MIN_LENGTH]
    if weak:
        print(f"passwords must be at least {MIN_LENGTH} characters: " + ", ".join(weak))
        return 2
    with psycopg.connect(admin_url, autocommit=True) as conn:
        for role, env in ROLE_ENV.items():
            # ALTER ROLE cannot take bind parameters; the value is quoted by psycopg.sql.Literal.
            statement = sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(role), sql.Literal(os.environ[env])
            )
            conn.execute(statement)
            print(f"role {role}: login enabled")
    return 0


if __name__ == "__main__":
    sys.exit(main())
