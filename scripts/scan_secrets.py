"""Repository secret scanner (T-1.2, security.md section 4).

Usage:
    python scripts/scan_secrets.py            # scan the working tree
    python scripts/scan_secrets.py FILE ...   # scan given files (pre-commit)

Exit code 0 = nothing found, 1 = findings (printed with file and line only, never the secret).
A line may carry the marker ``nosecret`` to be skipped (use only for documented placeholders).
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", ".tmp", ".bob", "__pycache__", ".next"}
SKIP_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".woff2", ".zip", ".lock"}
# Local, git-ignored files that legitimately hold secrets are not scanned (see .gitignore).
SKIP_NAMES = {".env"}
MAX_BYTES = 2_000_000

PATTERNS: dict[str, re.Pattern[str]] = {
    "private key block": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "AWS access key id": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "bearer/API token literal": re.compile(r"\b(?:sk|ghp|xox[bap])-[A-Za-z0-9_-]{16,}"),
    "password assignment with literal": re.compile(
        r"""(?i)\b(?:password|passwd|secret|api[_-]?key|token)\b\s*[:=]\s*['"][^'"\s]{6,}['"]"""
    ),
    "credentials inside URL": re.compile(r"[a-z][a-z0-9+.-]*://[^\s:/@'\"]+:[^\s:/@'\"]+@[^\s/'\"]+"),
}
ALLOW_MARKER = "nosecret"
# Obvious placeholders in URLs/values: ${VAR}, %s, <...>, empty, "changeme-example"
PLACEHOLDER = re.compile(r"\$\{|%s|%\(|<[^>]+>|\{\{|\$[A-Za-z_]+|example", re.IGNORECASE)


def iter_files(paths: Iterable[Path]) -> Iterator[Path]:
    for path in paths:
        if path.is_file():
            yield path
            continue
        for child in sorted(path.rglob("*")):
            if any(part in SKIP_DIRS for part in child.relative_to(path).parts):
                continue
            if child.is_file():
                yield child


def scan_file(path: Path) -> list[tuple[int, str]]:
    if path.suffix.lower() in SKIP_SUFFIXES or path.name in SKIP_NAMES:
        return []
    if path.stat().st_size > MAX_BYTES:
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []
    findings: list[tuple[int, str]] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if ALLOW_MARKER in line:
            continue
        for label, pattern in PATTERNS.items():
            match = pattern.search(line)
            if match and not PLACEHOLDER.search(match.group(0)):
                findings.append((number, label))
    return findings


def main(argv: list[str]) -> int:
    targets = [Path(a) for a in argv] if argv else [ROOT]
    total = 0
    for file in iter_files(targets):
        for number, label in scan_file(file):
            shown = file.resolve().relative_to(ROOT) if file.resolve().is_relative_to(ROOT) else file
            print(f"{shown}:{number}: possible secret ({label})")
            total += 1
    if total:
        print(f"{total} finding(s). Remove the value or load it from the environment.")
        return 1
    print("scan_secrets: no findings")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
