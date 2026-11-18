"""Unit tests for Stage 6 portfolio calculation kernel (Tech Spec §18)."""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

from atlas.calculation import (
    HoldingPriceInput,
    compute_snapshot,
    market_value,
    unrealised_pnl,
)


def test_market_value_formula() -> None:
    assert market_value(Decimal("10"), Decimal("190.25")) == Decimal("1902.50")


def test_unrealised_pnl_formula() -> None:
    # (200 - 150) * 10 = 500
    assert unrealised_pnl(Decimal("10"), Decimal("200"), Decimal("150")) == Decimal("500")
    # Loss
    assert unrealised_pnl(Decimal("2"), Decimal("90"), Decimal("100")) == Decimal("-20")


def test_weights_sum_to_one_for_priced_holdings() -> None:
    a, b = uuid4(), uuid4()
    snapshot = compute_snapshot(
        [
            HoldingPriceInput(a, Decimal("10"), Decimal("100"), Decimal("100")),
            HoldingPriceInput(b, Decimal("5"), None, Decimal("200")),
        ]
    )
    # MV: 1000 + 1000 = 2000 → weights 0.5 each
    weights = [h.weight for h in snapshot.holdings]
    assert weights == [Decimal("0.5"), Decimal("0.5")]
    assert sum(weights) == Decimal("1")
    assert snapshot.totals.total_priced_market_value == Decimal("2000")
    assert snapshot.totals.largest_weight == Decimal("0.5")


def test_missing_price_excluded_from_denominator() -> None:
    priced, missing = uuid4(), uuid4()
    snapshot = compute_snapshot(
        [
            HoldingPriceInput(priced, Decimal("2"), Decimal("50"), Decimal("100")),
            HoldingPriceInput(missing, Decimal("100"), Decimal("10"), None),
        ]
    )
    by_id = {h.holding_id: h for h in snapshot.holdings}
    assert by_id[priced].market_value == Decimal("200")
    assert by_id[priced].weight == Decimal("1")
    assert by_id[missing].market_value is None
    assert by_id[missing].weight is None
    assert by_id[missing].priced is False
    assert snapshot.totals.total_priced_market_value == Decimal("200")
    assert snapshot.totals.holding_count == 2
    assert snapshot.totals.priced_holding_count == 1
    assert snapshot.totals.largest_weight == Decimal("1")


def test_zero_priced_value_no_divide_by_zero() -> None:
    only = uuid4()
    snapshot = compute_snapshot([HoldingPriceInput(only, Decimal("5"), Decimal("10"), None)])
    assert snapshot.totals.total_priced_market_value == Decimal("0")
    assert snapshot.holdings[0].weight is None
    assert snapshot.totals.largest_weight is None


def test_pnl_only_when_cost_and_price_present() -> None:
    with_cost, without_cost, missing = uuid4(), uuid4(), uuid4()
    snapshot = compute_snapshot(
        [
            HoldingPriceInput(with_cost, Decimal("10"), Decimal("100"), Decimal("110")),
            HoldingPriceInput(without_cost, Decimal("10"), None, Decimal("110")),
            HoldingPriceInput(missing, Decimal("10"), Decimal("100"), None),
        ]
    )
    by_id = {h.holding_id: h for h in snapshot.holdings}
    assert by_id[with_cost].unrealised_pnl == Decimal("100")
    assert by_id[without_cost].unrealised_pnl is None
    assert by_id[missing].unrealised_pnl is None


def test_largest_holding_weight() -> None:
    small, large = uuid4(), uuid4()
    snapshot = compute_snapshot(
        [
            HoldingPriceInput(small, Decimal("1"), None, Decimal("100")),
            HoldingPriceInput(large, Decimal("4"), None, Decimal("100")),
        ]
    )
    # MV 100 vs 400 → weights 0.2 / 0.8
    assert snapshot.totals.largest_weight == Decimal("0.8")


def test_empty_book() -> None:
    snapshot = compute_snapshot([])
    assert snapshot.holdings == ()
    assert snapshot.totals.total_priced_market_value == Decimal("0")
    assert snapshot.totals.holding_count == 0
    assert snapshot.totals.largest_weight is None


def test_calculation_package_has_no_llm_or_web_imports() -> None:
    """AC-16: weights must not come from model text / LLM stack."""
    import ast
    from pathlib import Path

    import atlas.calculation as calc
    import atlas.calculation.portfolio as portfolio_mod

    forbidden_roots = {
        "fastapi",
        "sqlalchemy",
        "httpx",
        "openai",
        "anthropic",
        "atlas.modules.research",
        "atlas.infrastructure.llm",
        "atlas.infrastructure.research",
        "atlas.application.research_service",
        "atlas.application.research_pipeline",
    }
    for module in (calc, portfolio_mod):
        source = Path(module.__file__ or "").read_text(encoding="utf-8")
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            else:
                continue
            for name in names:
                assert not any(
                    name == root or name.startswith(f"{root}.") for root in forbidden_roots
                ), f"forbidden import {name!r} in {module.__file__}"
