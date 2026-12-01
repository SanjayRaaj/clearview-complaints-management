"""T-2.1 acceptance: schema hash pin, prompt-example validation, negative mutations, INV-09, INV-11."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import pytest

from backend.app import contracts

ROOT = Path(__file__).resolve().parent.parent.parent
PROMPTS = ROOT / "specs" / "04-prompt-contracts"

# Change control (CON Art. 1.3): any edit to a frozen schema must fail this test.
PINNED = {
    "triage": "951020ec28fbcaec6f521bb84481d37ac5e4ebb2ed5b52163a1f872cf36ca4f2",
    "evidence": "d312f6374a2911f808767ae78e2af1b5f43d8c1ca4912c2ab409fab7e1c51edb",
    "policy": "66d5a00027753032390f267d4ca1d91b1b1e55b96fa905d388ee0e9fac273250",
    "draft": "0f3ead8c8a0e47a5a0578c08c4e49d728a3efa43ea4ce1bd4cfa45af9a01772c",
}
EXPECTED_BLOCKS = {"triage": 3, "evidence": 3, "policy": 3, "draft": 4}
TAG = re.compile(
    r"<!--\s*validates-against:\s*(\w+)\s*-->\s*```json\s*(.*?)```",
    re.DOTALL,
)


def examples(agent: str) -> list[dict[str, Any]]:
    text = (PROMPTS / f"{agent}.prompt.md").read_text(encoding="utf-8")
    return [json.loads(body) for name, body in TAG.findall(text) if name == agent]


@pytest.mark.parametrize("name", contracts.SCHEMA_NAMES)
def test_schema_hash_is_pinned(name: str) -> None:
    assert contracts.schema_sha256(name) == PINNED[name]


def test_exactly_four_schemas_and_fifth_is_refused() -> None:
    assert len(contracts.SCHEMA_NAMES) == 4
    files = sorted(p.name for p in contracts.schema_dir().glob("*.schema.json"))
    assert files == [f"{n}.schema.json" for n in sorted(contracts.SCHEMA_NAMES)]
    with pytest.raises(ValueError, match="unknown schema name"):
        contracts.schema_path("orchestrator")
    with pytest.raises(ValueError, match="unknown schema name"):
        contracts.validate("review", {})


@pytest.mark.parametrize("agent", contracts.SCHEMA_NAMES)
def test_prompt_contract_examples_validate(agent: str) -> None:
    docs = examples(agent)
    assert len(docs) == EXPECTED_BLOCKS[agent]
    for doc in docs:
        assert contracts.validate(agent, doc) == []


def _triage_b() -> dict[str, Any]:
    return examples("triage")[1]  # example B: vulnerable


def _mutations() -> list[tuple[str, str, dict[str, Any]]]:
    """(id, schema, mutated document). Each must fail validation."""
    out: list[tuple[str, str, dict[str, Any]]] = []

    def add(label: str, schema: str, base: dict[str, Any], fn: Any) -> None:
        doc = copy.deepcopy(base)
        fn(doc)
        out.append((label, schema, doc))

    t = examples("triage")[0]
    add("triage-extra-field", "triage", t, lambda d: d.update(extra=1))
    add("triage-bad-channel", "triage", t, lambda d: d["payload"].update(channel="Fax"))
    add(
        "triage-sla-mismatch", "triage", t, lambda d: d["payload"]["priority"].update(sla_hours=72, tier="P1")
    )
    add("triage-bad-category", "triage", t, lambda d: d["payload"]["intent"].update(category="Other"))
    add("triage-missing-flags", "triage", t, lambda d: d.pop("flags"))
    add("triage-wrong-agent", "triage", t, lambda d: d["from_agent"].update(agent_id="orchestrator-agent"))

    def vuln_no_flag(d: dict[str, Any]) -> None:
        d["flags"]["vulnerable"] = False

    add("triage-vulnerable-flag-dropped", "triage", _triage_b(), vuln_no_flag)
    add(
        "triage-vulnerable-reason-dropped",
        "triage",
        _triage_b(),
        lambda d: d.update(human_review_reasons=[]),
    )
    add(
        "triage-vulnerable-hardstop-false",
        "triage",
        _triage_b(),
        lambda d: d["payload"]["vulnerability"].update(human_review_hard_stop=False),
    )
    unknown = examples("triage")[2]
    add("triage-unknown-reason-dropped", "triage", unknown, lambda d: d.update(human_review_reasons=[]))

    e = examples("evidence")[0]
    add(
        "evidence-bad-window",
        "evidence",
        e,
        lambda d: d["payload"]["evidence_package"]["t24_transactions"].update(window_days=30),
    )
    add("evidence-extra-field", "evidence", e, lambda d: d["payload"].update(extra=True))
    add("evidence-bad-status", "evidence", e, lambda d: d.update(status="ok"))

    p = examples("policy")[0]
    add(
        "policy-over-150-not-flagged",
        "policy",
        p,
        lambda d: d["payload"]["redress"].update(amount_gbp=151, exceeds_hitl_threshold=False),
    )
    add(
        "policy-150-flagged",
        "policy",
        p,
        lambda d: d["payload"]["redress"].update(amount_gbp=150, exceeds_hitl_threshold=True),
    )
    add("policy-bad-outcome", "policy", p, lambda d: d["payload"]["recommendation"].update(outcome="Maybe"))
    add(
        "policy-determined-no-citation",
        "policy",
        p,
        lambda d: d["payload"]["recommendation"].update(fca_disp_citations=[]),
    )

    dr = examples("draft")[0]
    add("draft-bad-threshold", "draft", dr, lambda d: d["payload"]["stp"].update(threshold=0.8))
    add("draft-no-audit-ref", "draft", dr, lambda d: d.update(audit_refs=[]))
    add(
        "draft-fourth-pathway",
        "draft",
        dr,
        lambda d: d["payload"].update(
            decision_pathways_available=["Approve & Dispatch", "Request Agent Re-triage", "Reject"]
        ),
    )
    add(
        "draft-low-confidence-eligible",
        "draft",
        dr,
        lambda d: d["payload"]["stp"].update(confidence=0.5, eligible=True),
    )
    add("draft-bad-timestamp", "draft", dr, lambda d: d["timestamps"].update(received_at="yesterday"))
    return out


@pytest.mark.parametrize(("label", "schema", "doc"), _mutations(), ids=[m[0] for m in _mutations()])
def test_negative_mutations_fail(label: str, schema: str, doc: dict[str, Any]) -> None:
    issues = contracts.validate(schema, doc)
    assert issues, f"{label} unexpectedly validated"


def test_issues_never_echo_instance_values() -> None:
    sentinel = "ZZ-SENTINEL-VALUE-123"
    doc = copy.deepcopy(examples("triage")[0])
    doc["payload"]["channel"] = sentinel
    doc["extra_" + sentinel] = sentinel
    issues = contracts.validate("triage", doc)
    assert issues
    # Paths may contain a key name (structure); values must never appear.
    assert all(sentinel not in i.rule for i in issues)
    assert all(sentinel not in i.path for i in issues if not i.path.endswith(sentinel))
    assert not any(sentinel in repr(i) and i.path.endswith("channel") for i in issues)


def test_error_objects_only_have_path_and_rule() -> None:
    issue = contracts.validate("triage", {})[0]
    assert set(vars(issue)) == {"path", "rule"}
