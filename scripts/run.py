"""Single entry point for the build/test targets in tasks.md section 3.

Usage:  python scripts/run.py <target>      (see scripts/run.ps1 and scripts/run.sh wrappers)

Targets that belong to a later phase print "not implemented (phase N)" and exit 3, so a stub can
never be mistaken for a pass.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
PY_TARGETS = ["scripts", "db", "tests", "backend", "agents"]
NOT_IMPLEMENTED = 3


def sh(*cmd: str, cwd: Path = ROOT) -> int:
    return subprocess.run(cmd, cwd=cwd, check=False).returncode  # noqa: S603


def compose(*args: str) -> int:
    engine = shutil.which("docker") or shutil.which("podman")
    if engine is None:
        print("up/down need docker or podman; neither is installed on this host.")
        return 1
    return sh(engine, "compose", "-f", "compose.yaml", *args)


def lint() -> int:
    code = sh(PY, "-m", "ruff", "check", *PY_TARGETS)
    code |= sh(PY, "-m", "ruff", "format", "--check", *PY_TARGETS)
    return code


def typecheck() -> int:
    return sh(PY, "-m", "mypy")


def migrate() -> int:
    return sh(PY, "-m", "alembic", "-c", "db/alembic.ini", "upgrade", "head")


def test_unit() -> int:
    return sh(PY, "-m", "pytest", "tests")


def seed() -> int:
    return sh(PY, "-m", "db.seed")


def test_contract() -> int:
    return sh(PY, "-m", "pytest", "tests/contract")


def test_integration() -> int:
    return sh(PY, "-m", "pytest", "tests/integration")


def test_e2e() -> int:
    return sh(PY, "-m", "pytest", "tests/e2e")


def eval_ground_truth() -> int:
    """Run the 300-case harness; it writes the report and database evaluation rows."""
    return sh(PY, "-m", "pytest", "tests/e2e/test_full_run.py")


def eval_perf() -> int:
    """Run the same measured batch; the report includes case and per-agent percentiles."""
    return eval_ground_truth()


def scan_security() -> int:
    code = sh(PY, "scripts/scan_secrets.py")
    code |= sh(PY, "-m", "pip_audit", "--require-hashes", "--disable-pip", "-r", "backend/requirements.txt")
    return code


def stub(name: str, phase: int) -> Callable[[], int]:
    def run() -> int:
        print(f"{name}: not implemented (phase {phase})")
        return NOT_IMPLEMENTED

    return run


TARGETS: dict[str, Callable[[], int]] = {
    "up": lambda: compose("up", "-d", "--wait"),
    "down": lambda: compose("down"),
    "migrate": migrate,
    "seed": seed,
    "lint": lint,
    "typecheck": typecheck,
    "test:contract": test_contract,
    "test:unit": test_unit,
    "test:integration": test_integration,
    "test:e2e": test_e2e,
    "eval:ground-truth": eval_ground_truth,
    "eval:perf": eval_perf,
    "scan:security": scan_security,
}


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in TARGETS:
        print("targets: " + ", ".join(TARGETS))
        return 2
    os.chdir(ROOT)
    return TARGETS[argv[0]]()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
