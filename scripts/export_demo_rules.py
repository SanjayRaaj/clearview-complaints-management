"""Export ``demo/demo_rules.yaml`` to ``frontend/src/data/demo-rules.json`` (the frontend has no YAML parser).

Usage:  python scripts/export_demo_rules.py          write the file
        python scripts/export_demo_rules.py --check  exit 1 if the committed file is out of date
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "demo" / "demo_rules.yaml"
TARGET = ROOT / "frontend" / "src" / "data" / "demo-rules.json"


def render() -> str:
    doc: dict[str, Any] = yaml.safe_load(SOURCE.read_text(encoding="utf-8"))
    out = {
        "version": doc["version"],
        "label": doc["label"],
        "rules": [
            {"id": r["id"], "stands_in_for": str(r["stands_in_for"]), "statement": r["statement"]}
            for r in doc["rules"]
        ],
    }
    return json.dumps(out, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    text = render()
    if argv == ["--check"]:
        current = TARGET.read_text(encoding="utf-8") if TARGET.exists() else ""
        if current != text:
            print("demo-rules.json is out of date; run scripts/export_demo_rules.py")
            return 1
        return 0
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {TARGET.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
