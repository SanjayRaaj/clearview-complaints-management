"""Mock ``context-broker-hybrid-query`` control: ``redress_amount`` (DEMO)."""

from __future__ import annotations

from typing import Any

import pytest

from backend.app import demo_knowledge as K
from backend.app.mock_servers import make_knowledge


def _amount(controls: dict[str, Any]) -> float:
    serve = make_knowledge(controls, None)
    ref = next(iter(K.POLICY_RULES))
    return float(serve("redress_rule", {"rule_ref": ref})["amount_gbp"])


def test_default_amount_comes_from_the_demo_rule() -> None:
    ref = next(iter(K.POLICY_RULES))
    assert _amount({}) == float(K.POLICY_RULES[ref]["redress_gbp"])


@pytest.mark.parametrize("value", [0, 25, 149.99, 150, 150.01, 500])
def test_valid_override_is_used(value: float) -> None:
    assert _amount({"redress_amount": value}) == float(value)


@pytest.mark.parametrize("value", [-1, 10_001, "150", None, True, [150]])
def test_invalid_override_is_ignored(value: object) -> None:
    ref = next(iter(K.POLICY_RULES))
    assert _amount({"redress_amount": value}) == float(K.POLICY_RULES[ref]["redress_gbp"])
