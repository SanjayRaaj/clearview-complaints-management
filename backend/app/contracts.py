"""Schema contract library (T-2.1).

Loads the four frozen handoff schemas read-only and validates documents against them.
Exactly four schema names exist (INV-11). Errors are returned as paths and rule names only, never
instance values (INV-09).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Final, Literal

from jsonschema import Draft202012Validator, FormatChecker

SchemaName = Literal["triage", "evidence", "policy", "draft"]
SCHEMA_NAMES: Final[tuple[SchemaName, ...]] = ("triage", "evidence", "policy", "draft")

# Candidate locations: repository checkout first, then the container layout (/app/specs/...).
_HERE = Path(__file__).resolve()
_CANDIDATES = (
    _HERE.parents[2] / "specs" / "03-agent-schemas",
    Path("/app/specs/03-agent-schemas"),
)


def schema_dir() -> Path:
    for candidate in _CANDIDATES:
        if candidate.is_dir():
            return candidate
    raise FileNotFoundError("agent schema directory not found")


@dataclass(frozen=True)
class ValidationIssue:
    """One validation failure. ``path`` is a JSON pointer, ``rule`` the JSON Schema keyword."""

    path: str
    rule: str


def schema_path(name: str) -> Path:
    if name not in SCHEMA_NAMES:
        raise ValueError("unknown schema name")  # a fifth schema can never be loaded (INV-11)
    return schema_dir() / f"{name}.schema.json"


def schema_sha256(name: str) -> str:
    return hashlib.sha256(schema_path(name).read_bytes()).hexdigest()


@lru_cache(maxsize=len(SCHEMA_NAMES))
def _validator(name: str) -> Draft202012Validator:
    schema = json.loads(schema_path(name).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


def validate(name: str, document: Any) -> list[ValidationIssue]:
    """Return all issues (empty list = valid). Never includes instance values."""
    validator = _validator(name)
    issues = [
        ValidationIssue(path="/" + "/".join(str(p) for p in err.absolute_path), rule=err.validator or "")
        for err in validator.iter_errors(document)
    ]
    issues.sort(key=lambda i: (i.path, i.rule))
    return issues


def is_valid(name: str, document: Any) -> bool:
    return not validate(name, document)
