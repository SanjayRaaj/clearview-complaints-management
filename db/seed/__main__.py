"""CLI: ``python -m db.seed`` loads the dataset; ``--csv PATH`` also writes the review export.

Environment: ``SEED_DATABASE_URL`` (owner/migrator connection; never ``app_rw``). ``DEMO_NOW`` anchors the
dataset on the demo clock; it defaults to the fixed anchor so exports are reproducible.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import psycopg

from db.seed.generate import DEFAULT_ANCHOR, build, report_json, to_csv
from db.seed.load import load


def _anchor() -> datetime:
    pinned = os.environ.get("DEMO_NOW")
    if not pinned:
        return DEFAULT_ANCHOR
    return datetime.fromisoformat(pinned.replace("Z", "+00:00")).astimezone(UTC)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m db.seed")
    parser.add_argument("--csv", type=Path, help="write the review export to this path")
    parser.add_argument("--report", type=Path, help="write the dataset report (JSON) to this path")
    parser.add_argument("--no-load", action="store_true", help="generate only; do not touch a database")
    args = parser.parse_args(argv)

    records = build(_anchor())
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        args.csv.write_text(to_csv(records), encoding="utf-8", newline="")
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(report_json(records) + "\n", encoding="utf-8", newline="")
    if args.no_load:
        print(f"generated {len(records)} complaints (not loaded)")
        return 0
    url = os.environ.get("SEED_DATABASE_URL")
    if not url:
        print("SEED_DATABASE_URL is not set")
        return 2
    with psycopg.connect(
        url.replace("postgresql+psycopg://", "postgresql://", 1), connect_timeout=10
    ) as conn:
        load(conn, records)
        row = conn.execute("SELECT count(*) FROM complaints").fetchone()
    print(f"seed complete: {row[0] if row else 0} complaints in database")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
