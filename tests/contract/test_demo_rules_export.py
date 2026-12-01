"""The frontend's demo-rules.json must stay in sync with demo/demo_rules.yaml."""

from __future__ import annotations

import json

import yaml

from scripts.export_demo_rules import SOURCE, TARGET, render


def test_frontend_copy_is_current() -> None:
    assert TARGET.exists(), "run scripts/export_demo_rules.py"
    assert TARGET.read_text(encoding="utf-8") == render()


def test_all_rules_present_and_labelled_demo() -> None:
    doc = yaml.safe_load(SOURCE.read_text(encoding="utf-8"))
    assert doc["label"] == "DEMO"
    exported = json.loads(TARGET.read_text(encoding="utf-8"))
    ids = [r["id"] for r in exported["rules"]]
    assert ids == [f"DR-{n:02d}" for n in range(1, 27)]
