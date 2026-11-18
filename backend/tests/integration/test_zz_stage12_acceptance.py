"""Stage 12 — product acceptance regression suite.

These tests exist to prove PRD v0.1 §15/§16/§17 requirements directly, rather
than to re-test Stage 0–11 implementation details. Each test names the PRD
requirement it proves so the acceptance matrix in
`docs/engineering/STAGE-12-ACCEPTANCE-TESTING.md` stays traceable.

No new product capability is exercised here. Everything runs against the
Stage 4 fixture market-data provider and the Stage 8 fixture research provider
(D3/D7/D17 remain open product decisions).
"""

from __future__ import annotations

from collections.abc import Generator
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from atlas.api.deps import (
    get_db,
    get_fixture_provider_for_tests,
    get_fixture_research_provider_for_tests,
)
from atlas.config import clear_settings_cache, get_settings
from atlas.infrastructure.db import reset_engine
from atlas.infrastructure.identity.rate_limit import reset_all_rate_limiters
from atlas.infrastructure.instruments import seed_fixture_instruments
from atlas.infrastructure.persistence.models import Evidence, Instrument, Portfolio
from atlas.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tests.integration.job_helpers import process_until_settled

COOKIE = "atlas_session"
PASSWORD = "correct-horse-1"

# Fixture universe roles (see atlas/infrastructure/market_data/fixture_universe.py)
PRICED_EQUITY = "AAPL"
PRICED_EQUITY_2 = "MSFT"
PRICED_ETF = "SPY"
UNPRICED_EQUITY = "ZZNQ"  # has_quote=False -> MISSING_PRICE
NO_HISTORY_EQUITY = "ZZNH"
STALE_EQUITY = "ZZST"


@pytest.fixture(autouse=True)
def _reset_limiters() -> Generator[None]:
    reset_all_rate_limiters()
    yield
    reset_all_rate_limiters()


@pytest.fixture
def api_client(db_session: Session) -> Generator[TestClient]:
    clear_settings_cache()
    reset_engine()
    get_fixture_provider_for_tests().set_fail_closed(False)
    get_fixture_research_provider_for_tests().set_fail_closed(False)
    seed_fixture_instruments(db_session)

    def override_get_db() -> Generator[Session]:
        yield db_session

    application = create_app()
    application.dependency_overrides[get_db] = override_get_db
    client = TestClient(application, headers={"Origin": get_settings().web_origin})
    try:
        yield client
    finally:
        get_fixture_provider_for_tests().set_fail_closed(False)
        get_fixture_research_provider_for_tests().set_fail_closed(False)
        application.dependency_overrides.clear()
        clear_settings_cache()
        reset_engine()


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------


def _register(client: TestClient, prefix: str = "s12") -> dict[str, Any]:
    email = f"{prefix}-{uuid4().hex[:10]}@example.com"
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    return {"email": email, "user": response.json()["user"]}


def _logout(client: TestClient) -> None:
    assert client.post("/api/v1/auth/logout").status_code == 204
    client.cookies.clear()


def _add_holding(
    client: TestClient,
    symbol: str,
    quantity: str,
    average_cost: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"symbol": symbol, "quantity": quantity}
    if average_cost is not None:
        payload["average_cost"] = average_cost
    response = client.post("/api/v1/portfolio/holdings", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _holding_for(book: dict[str, Any], symbol: str) -> dict[str, Any]:
    for holding in book["holdings"]:
        if holding["instrument"]["symbol"] == symbol:
            return holding
    raise AssertionError(f"{symbol} not present in portfolio response")


def _settle(db_session: Session, artifact_id: Any) -> str:
    """Drain the shared queue until this artifact is terminal; return its status."""
    return process_until_settled(db_session, artifact_id)


def _ready_artifact(
    client: TestClient,
    db_session: Session,
    symbol: str = PRICED_EQUITY,
    horizon: str = "SHORT",
) -> dict[str, Any]:
    generate = client.post(f"/api/v1/research/{symbol}/generate", json={"horizon": horizon})
    assert generate.status_code == 202, generate.text
    assert _settle(db_session, generate.json()["artifact_id"]) == "READY"
    lens = client.get(f"/api/v1/research/{symbol}", params={"horizon": horizon})
    assert lens.status_code == 200
    payload = lens.json()
    assert payload["status"] == "READY", payload
    return payload


# ==========================================================================
# J5 / FR-15..FR-19 / AC-13..AC-18 — deterministic portfolio calculation
# ==========================================================================


def test_j5_case_a_single_priced_holding_is_full_weight(api_client: TestClient) -> None:
    """AC-13 (single-name case): a lone priced holding is 100% of the priced book."""
    _register(api_client)
    book = _add_holding(api_client, PRICED_EQUITY, "10")

    holding = _holding_for(book, PRICED_EQUITY)
    assert holding["pricing_status"] == "PRICED"
    assert Decimal(holding["weight"]) == Decimal("1")
    assert book["totals"]["concentration"]["largest_weight"] == holding["weight"]
    assert book["totals"]["concentration"]["holding_count"] == 1

    # FR-16: market value is quantity * price, computed server-side.
    expected = Decimal(holding["quantity"]) * Decimal(holding["price"]["value"])
    assert Decimal(holding["market_value"]) == expected
    assert Decimal(book["totals"]["total_priced_market_value"]) == expected


def test_j5_case_b_two_priced_holdings_weights_sum_to_one(api_client: TestClient) -> None:
    """AC-13: displayed weights sum to 100% of the priced book."""
    _register(api_client)
    _add_holding(api_client, PRICED_EQUITY, "10")
    book = _add_holding(api_client, PRICED_EQUITY_2, "4")

    weights = [Decimal(h["weight"]) for h in book["holdings"]]
    assert len(weights) == 2
    assert all(w > 0 for w in weights)
    # Decimal quantisation may leave a sub-cent residue; ordinary display rounding.
    assert abs(sum(weights) - Decimal("1")) < Decimal("0.0001")

    total = Decimal(book["totals"]["total_priced_market_value"])
    assert total == sum(Decimal(h["market_value"]) for h in book["holdings"])

    # AC-18: concentration reports the largest actual weight.
    assert Decimal(book["totals"]["concentration"]["largest_weight"]) == max(weights)


def test_j5_case_c_unpriced_holding_visible_and_excluded_from_denominator(
    api_client: TestClient,
) -> None:
    """AC-14 / FR-16: unpriced holdings stay visible, carry a reason, and are
    excluded from the weight denominator rather than silently weighted zero."""
    _register(api_client)
    _add_holding(api_client, PRICED_EQUITY, "10")
    book = _add_holding(api_client, UNPRICED_EQUITY, "25")

    priced = _holding_for(book, PRICED_EQUITY)
    unpriced = _holding_for(book, UNPRICED_EQUITY)

    # Visible, but never zero-filled.
    assert unpriced["pricing_status"] == "MISSING_PRICE"
    assert unpriced["pricing_reason"] is not None
    assert unpriced["price"] is None
    assert unpriced["market_value"] is None
    assert unpriced["weight"] is None
    assert unpriced["unrealised_pnl"] is None

    # Denominator contains only the priced holding, so it is the whole priced book.
    assert Decimal(priced["weight"]) == Decimal("1")
    assert Decimal(book["totals"]["total_priced_market_value"]) == Decimal(priced["market_value"])

    # FR-19: counts distinguish the book from the priced book.
    concentration = book["totals"]["concentration"]
    assert concentration["holding_count"] == 2
    assert concentration["priced_holding_count"] == 1


def test_j5_case_d_unrealised_pnl_matches_specified_formula(api_client: TestClient) -> None:
    """AC-15 / FR-17: P&L vs user-entered average cost = (price - cost) * quantity."""
    _register(api_client)
    book = _add_holding(api_client, PRICED_EQUITY, "10", average_cost="100")

    holding = _holding_for(book, PRICED_EQUITY)
    assert holding["pricing_status"] == "PRICED"
    price = Decimal(holding["price"]["value"])
    quantity = Decimal(holding["quantity"])
    cost = Decimal(holding["average_cost"])
    assert Decimal(holding["unrealised_pnl"]) == (price - cost) * quantity


def test_j5_case_d_no_pnl_without_average_cost(api_client: TestClient) -> None:
    """FR-17: P&L is only shown where the user supplied a cost basis."""
    _register(api_client)
    book = _add_holding(api_client, PRICED_EQUITY, "10")
    holding = _holding_for(book, PRICED_EQUITY)
    assert holding["average_cost"] is None
    assert holding["unrealised_pnl"] is None


def test_j5_case_e_book_with_no_prices_fabricates_nothing(api_client: TestClient) -> None:
    """AC-14 / NFR-9: a wholly unpriced book reports no value rather than 0."""
    _register(api_client)
    book = _add_holding(api_client, UNPRICED_EQUITY, "25")

    holding = _holding_for(book, UNPRICED_EQUITY)
    assert holding["market_value"] is None
    assert holding["weight"] is None

    concentration = book["totals"]["concentration"]
    # No priced holdings -> no largest weight at all, not a misleading 0%.
    assert concentration["largest_weight"] is None
    assert concentration["priced_holding_count"] == 0
    assert book["as_of"] is None
    assert book["valuation_note"]


def test_j5_provider_outage_degrades_without_dropping_the_book(
    api_client: TestClient,
) -> None:
    """NFR-9: on a quote-provider outage the book still loads from Atlas storage."""
    _register(api_client)
    _add_holding(api_client, PRICED_EQUITY, "10")

    get_fixture_provider_for_tests().set_fail_closed(True)
    response = api_client.get("/api/v1/portfolio")
    assert response.status_code == 200, response.text
    book = response.json()

    holding = _holding_for(book, PRICED_EQUITY)
    assert holding["quantity"].startswith("10")
    assert holding["pricing_status"] == "MISSING_PRICE"
    assert holding["pricing_reason"] == "PROVIDER_UNAVAILABLE"
    assert holding["market_value"] is None
    assert holding["weight"] is None


# ==========================================================================
# J4 / FR-13, FR-14 / AC-12, AC-17 — the book itself
# ==========================================================================


def test_j4_exactly_one_portfolio_per_user(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """AC-17: repeated portfolio use never creates a second book."""
    user = _register(api_client)["user"]

    for _ in range(3):
        assert api_client.get("/api/v1/portfolio").status_code == 200
    _add_holding(api_client, PRICED_EQUITY, "1")
    _add_holding(api_client, PRICED_ETF, "2")

    count = db_session.execute(
        select(func.count()).select_from(Portfolio).where(Portfolio.user_id == user["id"])
    ).scalar_one()
    assert count == 1

    # POD-2 / NFR-12: the single book is USD.
    assert api_client.get("/api/v1/portfolio").json()["portfolio"]["base_currency"] == "USD"


@pytest.mark.parametrize("quantity", ["0", "-1", "-0.0001"])
def test_j4_non_positive_quantity_rejected(api_client: TestClient, quantity: str) -> None:
    """FR-13: long-only book — quantity must be positive."""
    _register(api_client)
    response = api_client.post(
        "/api/v1/portfolio/holdings",
        json={"symbol": PRICED_EQUITY, "quantity": quantity},
    )
    assert response.status_code in {400, 422}, response.text


def test_j4_holding_persists_edits_and_deletes(api_client: TestClient) -> None:
    """AC-12 / FR-14: add, reload, edit, delete round-trip."""
    _register(api_client)
    book = _add_holding(api_client, PRICED_EQUITY, "10", average_cost="100")
    holding_id = _holding_for(book, PRICED_EQUITY)["id"]

    reloaded = _holding_for(api_client.get("/api/v1/portfolio").json(), PRICED_EQUITY)
    assert Decimal(reloaded["quantity"]) == Decimal("10")
    assert Decimal(reloaded["average_cost"]) == Decimal("100")

    patched = api_client.patch(
        f"/api/v1/portfolio/holdings/{holding_id}",
        json={"quantity": "12", "average_cost": "105"},
    )
    assert patched.status_code == 200, patched.text
    edited = _holding_for(patched.json(), PRICED_EQUITY)
    assert Decimal(edited["quantity"]) == Decimal("12")
    assert Decimal(edited["average_cost"]) == Decimal("105")

    deleted = api_client.delete(f"/api/v1/portfolio/holdings/{holding_id}")
    assert deleted.status_code == 200, deleted.text
    assert api_client.get("/api/v1/portfolio").json()["holdings"] == []


def test_j4_patch_cannot_change_the_instrument(api_client: TestClient) -> None:
    """FR-14: the instrument of a holding is immutable — no silent re-pointing."""
    _register(api_client)
    book = _add_holding(api_client, PRICED_EQUITY, "10")
    holding = _holding_for(book, PRICED_EQUITY)

    for payload in (
        {"quantity": "10", "symbol": PRICED_ETF},
        {"quantity": "10", "instrument_id": str(uuid4())},
    ):
        response = api_client.patch(
            f"/api/v1/portfolio/holdings/{holding['id']}",
            json=payload,
        )
        assert response.status_code in {400, 422}, response.text

    unchanged = _holding_for(api_client.get("/api/v1/portfolio").json(), PRICED_EQUITY)
    assert unchanged["instrument"]["symbol"] == PRICED_EQUITY
    assert unchanged["instrument"]["id"] == holding["instrument"]["id"]


# ==========================================================================
# FR-3, FR-N6 / AC-25 — universe and exclusions
# ==========================================================================


@pytest.mark.parametrize("instrument_type", ["OPTION", "CRYPTO"])
def test_ac25_options_and_crypto_cannot_be_held_or_watched(
    api_client: TestClient,
    db_session: Session,
    instrument_type: str,
) -> None:
    """AC-25 / FR-N6: excluded instrument classes are refused everywhere."""
    _register(api_client)
    symbol = f"XX{instrument_type[:3]}"
    db_session.add(
        Instrument(
            symbol=symbol,
            name=f"Unsupported {instrument_type}",
            instrument_type=instrument_type,
            currency="USD",
            is_active=True,
        )
    )
    db_session.flush()

    watch = api_client.post("/api/v1/watchlist/items", json={"symbol": symbol})
    assert watch.status_code == 404
    assert watch.json()["error"]["code"] == "UNSUPPORTED_INSTRUMENT"

    hold = api_client.post(
        "/api/v1/portfolio/holdings",
        json={"symbol": symbol, "quantity": "1"},
    )
    assert hold.status_code == 404
    assert hold.json()["error"]["code"] == "UNSUPPORTED_INSTRUMENT"

    note = api_client.post(f"/api/v1/instruments/{symbol}/notes", json={"body": "x"})
    assert note.status_code == 404
    assert note.json()["error"]["code"] == "UNSUPPORTED_INSTRUMENT"

    research = api_client.post(
        f"/api/v1/research/{symbol}/generate",
        json={"horizon": "SHORT"},
    )
    assert research.status_code == 404
    assert research.json()["error"]["code"] == "UNSUPPORTED_INSTRUMENT"

    # Excluded classes are not discoverable through search either.
    search = api_client.get("/api/v1/instruments", params={"query": symbol})
    assert search.status_code == 200
    assert all(item["symbol"] != symbol for item in search.json()["items"])


def test_ac23_no_excluded_product_surface_is_routed() -> None:
    """AC-23 / AC-24 / FR-N1..FR-N5: the API exposes no excluded capability."""
    application = create_app()
    paths = {getattr(route, "path", "") for route in application.routes}
    blob = " ".join(paths).lower()

    for forbidden in (
        "prediction",
        "decision",
        "recommend",
        "market-context",
        "market_context",
        "order",
        "trade",
        "broker",
        "alert",
        "optimis",
        "optimiz",
        "target-price",
        "position-siz",
        "paper",
        "billing",
        "backtest",
    ):
        assert forbidden not in blob, f"excluded surface routed: {forbidden}"


# ==========================================================================
# J6 / FR-20..FR-22 / AC-19 — research lenses
# ==========================================================================


def test_j6_three_distinct_lenses_with_pod4_horizons(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """AC-19: three distinct labelled lenses, not one dump shown three ways."""
    _register(api_client)

    lenses = api_client.get(f"/api/v1/research/{PRICED_EQUITY}")
    assert lenses.status_code == 200
    horizons = [lens["horizon"] for lens in lenses.json()["lenses"]]
    assert horizons == ["SHORT", "MEDIUM", "LONG"]
    # Empty state per lens, not backfilled chatter (FR-21).
    assert all(lens["status"] == "EMPTY" for lens in lenses.json()["lenses"])
    assert all(lens.get("body") in (None, "") for lens in lenses.json()["lenses"])

    bodies: list[str] = []
    for horizon in ("SHORT", "MEDIUM", "LONG"):
        payload = _ready_artifact(api_client, db_session, horizon=horizon)
        assert payload["horizon"] == horizon
        bodies.append(payload["body"])

    assert len({*bodies}) == 3, "lenses must be distinct, not one body relabelled"


@pytest.mark.parametrize("horizon", ["INTRADAY", "short", "", "1D", "FOREVER"])
def test_j6_invalid_horizon_rejected(api_client: TestClient, horizon: str) -> None:
    """FR-20: the horizon vocabulary is closed to POD-4 values."""
    _register(api_client)
    response = api_client.post(
        f"/api/v1/research/{PRICED_EQUITY}/generate",
        json={"horizon": horizon},
    )
    assert response.status_code in {400, 422}, response.text


def test_j6_ready_research_carries_no_directive_language(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """FR-22 / FR-5 / AC-4: generated research issues no directives."""
    _register(api_client)
    for horizon in ("SHORT", "MEDIUM", "LONG"):
        payload = _ready_artifact(api_client, db_session, horizon=horizon)
        body = payload["body"].lower()
        for phrase in (
            "you should buy",
            "you should sell",
            "strong buy",
            "target price",
            "price target",
            "expected return",
            "guaranteed",
            "beat the market",
            "will rise",
            "will fall",
            "entry zone",
            "position size",
        ):
            assert phrase not in body, f"directive language in research body: {phrase}"


def test_j6_generation_is_asynchronous(api_client: TestClient, db_session: Session) -> None:
    """FR-20 pipeline shape: generate returns PENDING before a worker runs."""
    _register(api_client)
    generate = api_client.post(
        f"/api/v1/research/{PRICED_EQUITY}/generate",
        json={"horizon": "SHORT"},
    )
    assert generate.status_code == 202
    assert generate.json()["status"] == "PENDING"

    pending = api_client.get(
        f"/api/v1/research/{PRICED_EQUITY}", params={"horizon": "SHORT"}
    ).json()
    assert pending["status"] == "PENDING"
    # Nothing is shown as research while it is still pending.
    assert not pending.get("body")
    assert not pending.get("evidence_ids")

    assert _settle(db_session, generate.json()["artifact_id"]) == "READY"
    assert (
        api_client.get(f"/api/v1/research/{PRICED_EQUITY}", params={"horizon": "SHORT"}).json()[
            "status"
        ]
        == "READY"
    )


def test_j6_provider_outage_is_explicit(api_client: TestClient) -> None:
    """NFR-9 / J9: an LLM outage is an explicit state, not fabricated research."""
    _register(api_client)
    get_fixture_research_provider_for_tests().set_fail_closed(True)
    response = api_client.post(
        f"/api/v1/research/{PRICED_EQUITY}/generate",
        json={"horizon": "SHORT"},
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "LLM_UNAVAILABLE"


# ==========================================================================
# J7 / FR-23..FR-25 / AC-20, AC-21 — Evidence provenance and integrity
# ==========================================================================


def test_j7_provenance_exposes_evidence_as_first_class_fields(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """AC-20 / FR-23 / FR-24: provenance is structured, not prose in the body."""
    _register(api_client)
    payload = _ready_artifact(api_client, db_session)

    response = api_client.get(f"/api/v1/research/artifacts/{payload['artifact_id']}/evidence")
    assert response.status_code == 200
    provenance = response.json()

    assert provenance["generated_at"]
    assert provenance["model_version"]
    assert provenance["prompt_version"]
    assert provenance["status"] == "READY"
    assert len(provenance["evidence"]) >= 1

    for item in provenance["evidence"]:
        # Sources are addressable fields (FR-23), not only prose.
        assert item["source"]
        assert item["source_type"]
        assert item["claim_excerpt"]
        assert item["captured_at"]
        assert item["horizon"] == payload["horizon"]
        # NFR-2: provenance timestamps are visible per record.
        assert item["created_at"]


def test_j7_evidence_is_addressable_and_stable(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """FR-23 / §21 evidence integrity: identity, timestamps and versions are stable."""
    _register(api_client)
    payload = _ready_artifact(api_client, db_session)
    evidence_id = payload["evidence_ids"][0]

    first = api_client.get(f"/api/v1/evidence/{evidence_id}")
    assert first.status_code == 200
    second = api_client.get(f"/api/v1/evidence/{evidence_id}")
    assert second.json() == first.json(), "Evidence must not drift between reads"

    record = first.json()
    assert record["id"] == evidence_id
    assert record["generated_artifact_id"] == payload["artifact_id"]
    assert record["integrity_hash"]
    assert record["model_version"] == payload["model_version"]
    assert record["prompt_version"] == payload["prompt_version"]

    # The persisted integrity hash is derived from claim + source, so a silent
    # rewrite of the claim would no longer match the stored hash.
    stored = db_session.execute(select(Evidence).where(Evidence.id == evidence_id)).scalar_one()
    assert stored.integrity_hash == record["integrity_hash"]


def test_j7_look_ahead_source_precedes_capture_precedes_generation(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """NFR-13: nothing may be presented as known before it was published."""
    _register(api_client)
    payload = _ready_artifact(api_client, db_session)
    provenance = api_client.get(
        f"/api/v1/research/artifacts/{payload['artifact_id']}/evidence"
    ).json()

    generated_at = provenance["generated_at"]
    assert generated_at

    for item in provenance["evidence"]:
        published = item["source_published_at"]
        captured = item["captured_at"]
        # A source may not be published after Atlas captured it...
        if published is not None:
            assert published <= captured, (item, "source published after capture")
        # ...and evidence may not be captured after the artifact was generated.
        assert captured <= generated_at, (item, "evidence captured after generation")


def test_ac21_no_sources_means_no_sourced_research_and_no_evidence(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """AC-21 / FR-25: without sources the artifact is not shown as sourced
    research and no Evidence claiming a source is minted."""
    _register(api_client)
    # UNPRICED_EQUITY is deliberately absent from the fixture research corpus.
    generate = api_client.post(
        f"/api/v1/research/{UNPRICED_EQUITY}/generate",
        json={"horizon": "SHORT"},
    )
    assert generate.status_code == 202
    artifact_id = generate.json()["artifact_id"]
    assert _settle(db_session, artifact_id) in {"FAILED", "REJECTED"}

    lens = api_client.get(f"/api/v1/research/{UNPRICED_EQUITY}", params={"horizon": "SHORT"}).json()
    assert lens["status"] in {"FAILED", "REJECTED"}
    assert not lens.get("body"), "unsourced output must not be shown as research"
    assert not lens.get("evidence_ids")
    assert lens.get("message")

    provenance = api_client.get(f"/api/v1/research/artifacts/{artifact_id}/evidence").json()
    assert provenance["evidence"] == []

    minted = db_session.execute(
        select(func.count())
        .select_from(Evidence)
        .where(Evidence.generated_artifact_id == artifact_id)
    ).scalar_one()
    assert minted == 0, "no Evidence may be created for an unsourced artifact"


# ==========================================================================
# J8 / FR-26 / AC-22 — private notes
# ==========================================================================


def test_j8_note_lifecycle_and_validation(api_client: TestClient) -> None:
    """AC-22 / FR-26: create, read, edit, delete with timestamps."""
    _register(api_client)

    empty = api_client.get(f"/api/v1/instruments/{PRICED_EQUITY}/notes")
    assert empty.status_code == 200
    assert empty.json()["items"] == []

    created = api_client.post(
        f"/api/v1/instruments/{PRICED_EQUITY}/notes",
        json={"body": "Why I am watching this name."},
    )
    assert created.status_code == 201
    note = created.json()
    assert note["created_at"] and note["updated_at"]

    listed = api_client.get(f"/api/v1/instruments/{PRICED_EQUITY}/notes").json()["items"]
    assert [item["id"] for item in listed] == [note["id"]]

    edited = api_client.patch(f"/api/v1/notes/{note['id']}", json={"body": "Revised thesis."})
    assert edited.status_code == 200
    assert edited.json()["body"] == "Revised thesis."

    assert api_client.delete(f"/api/v1/notes/{note['id']}").status_code == 204
    assert api_client.get(f"/api/v1/notes/{note['id']}").status_code == 404
    assert api_client.get(f"/api/v1/instruments/{PRICED_EQUITY}/notes").json()["items"] == []


@pytest.mark.parametrize("body", ["", "   ", "\t\n  "])
def test_j8_blank_note_rejected(api_client: TestClient, body: str) -> None:
    """FR-26: whitespace-only notes are not notes."""
    _register(api_client)
    response = api_client.post(
        f"/api/v1/instruments/{PRICED_EQUITY}/notes",
        json={"body": body},
    )
    assert response.status_code in {400, 422}, response.text


def test_j8_oversized_note_rejected(api_client: TestClient) -> None:
    """FR-26: note length is bounded and the limit is reported honestly."""
    _register(api_client)
    response = api_client.post(
        f"/api/v1/instruments/{PRICED_EQUITY}/notes",
        json={"body": "x" * 100_000},
    )
    assert response.status_code in {400, 413, 422}, response.text


def test_j8_note_content_never_reaches_research_output(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """D17 fallback: private notes are not inputs to research or Evidence."""
    _register(api_client)
    secret = f"private-thesis-marker-{uuid4().hex}"
    created = api_client.post(
        f"/api/v1/instruments/{PRICED_EQUITY}/notes",
        json={"body": secret},
    )
    assert created.status_code == 201

    payload = _ready_artifact(api_client, db_session)
    assert secret not in payload["body"]

    provenance = api_client.get(
        f"/api/v1/research/artifacts/{payload['artifact_id']}/evidence"
    ).text
    assert secret not in provenance


# ==========================================================================
# J9 / FR-8, FR-11 / AC-7 — honest degradation
# ==========================================================================


@pytest.mark.parametrize(
    "symbol",
    ["ZZZZNOTREAL", "NOSUCH", "'; DROP TABLE users;--", "<script>", "  ", "%00"],
)
def test_j9_unknown_and_garbage_symbols_never_fabricate_identity(
    api_client: TestClient,
    symbol: str,
) -> None:
    """AC-7 / FR-8: garbage in, explicit state out — never an invented company."""
    _register(api_client)
    response = api_client.get(f"/api/v1/instruments/{symbol}")
    assert response.status_code in {400, 404, 422}, response.text

    body = response.json()
    assert "error" in body
    # No fabricated instrument identity leaks through the error envelope.
    assert "name" not in body
    assert "instrument_type" not in body
    assert "quote" not in body


def test_j9_missing_quote_is_labelled_not_zeroed(api_client: TestClient) -> None:
    """FR-9 / AC-14: a missing quote is an explicit MISSING state, never 0."""
    _register(api_client)
    detail = api_client.get(f"/api/v1/instruments/{UNPRICED_EQUITY}")
    assert detail.status_code == 200
    quote = detail.json()["quote"]
    assert quote["availability"] == "MISSING"
    assert quote["price"] is None
    assert quote["as_of"] is None


def test_j9_missing_history_is_explicit(api_client: TestClient) -> None:
    """FR-10 / NFR-9: no history yields NO_DATA rather than an empty silent chart."""
    _register(api_client)
    response = api_client.get(
        f"/api/v1/market-data/history/{NO_HISTORY_EQUITY}",
        params={"from": "2024-01-01", "to": "2026-08-28"},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NO_DATA"


def test_j9_provider_outage_is_explicit_not_silent(api_client: TestClient) -> None:
    """NFR-9: vendor outage surfaces PROVIDER_UNAVAILABLE, not a fake quote."""
    _register(api_client)
    get_fixture_provider_for_tests().set_fail_closed(True)
    response = api_client.get(f"/api/v1/market-data/quotes/{PRICED_EQUITY}")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "PROVIDER_UNAVAILABLE"


def test_j2_quote_is_usd_as_of_and_never_live(api_client: TestClient) -> None:
    """AC-8/9/10 + FR-9/FR-11: USD, as-of present, never labelled live."""
    _register(api_client)
    for symbol in (PRICED_EQUITY, PRICED_ETF):
        quote = api_client.get(f"/api/v1/market-data/quotes/{symbol}").json()
        assert quote["currency"] == "USD"
        assert quote["as_of"]
        assert quote["cadence"] in {"DELAYED", "EOD"}
        assert quote["is_delayed"] is True
        assert "LIVE" not in str(quote).upper().replace("DELIVE", "")

    stale = api_client.get(f"/api/v1/market-data/quotes/{STALE_EQUITY}").json()
    assert stale["stale"] is True, "stale data must be labelled stale, not shown as current"


def test_j2_history_is_labelled_and_not_forward_dated(api_client: TestClient) -> None:
    """FR-10 / NFR-13: range and adjustment policy are stated; no future points."""
    _register(api_client)
    response = api_client.get(
        f"/api/v1/market-data/history/{PRICED_EQUITY}",
        params={"from": "2024-01-01", "to": "2026-08-28"},
    )
    assert response.status_code == 200
    history = response.json()
    assert history["adjustment_policy"]
    assert history["range_start"] and history["range_end"]
    assert history["points"]

    quote = api_client.get(f"/api/v1/market-data/quotes/{PRICED_EQUITY}").json()
    as_of_date = quote["as_of"][:10]
    sessions = [point["session_date"] for point in history["points"]]

    # NFR-13: no session may postdate the quote the page presents as current,
    # and the returned window may not exceed the requested range.
    assert max(sessions) <= as_of_date, "history point postdates the quote as-of"
    assert min(sessions) >= history["range_start"]
    assert max(sessions) <= history["range_end"]
    assert sessions == sorted(sessions), "history must be chronologically ordered"


def test_j2_equity_and_etf_types_are_distinguished(api_client: TestClient) -> None:
    """AC-5 / AC-6 / FR-7: ETFs are not shown as generic stock."""
    _register(api_client)
    equity = api_client.get(f"/api/v1/instruments/{PRICED_EQUITY}").json()
    etf = api_client.get(f"/api/v1/instruments/{PRICED_ETF}").json()

    assert equity["instrument_type"] == "EQUITY"
    assert etf["instrument_type"] == "ETF"
    assert equity["name"] and etf["name"]
    assert equity["currency"] == etf["currency"] == "USD"


def test_j2_search_by_ticker_and_by_name(api_client: TestClient) -> None:
    """FR-6: ticker search, plus name search where the provider supports it."""
    _register(api_client)
    by_ticker = api_client.get("/api/v1/instruments", params={"query": PRICED_EQUITY})
    assert by_ticker.status_code == 200
    assert any(item["symbol"] == PRICED_EQUITY for item in by_ticker.json()["items"])

    by_name = api_client.get("/api/v1/instruments", params={"query": "Apple"})
    assert by_name.status_code == 200
    assert any(item["symbol"] == PRICED_EQUITY for item in by_name.json()["items"])


# ==========================================================================
# J1, FR-2, FR-3, NFR-5 — data isolation matrix (User A vs User B)
# ==========================================================================


def test_j1_empty_workspace_for_a_brand_new_user(api_client: TestClient) -> None:
    """AC-1 / J1: a new account starts empty and owns nothing of anyone else's."""
    _register(api_client)
    assert api_client.get("/api/v1/auth/me").status_code == 200
    assert api_client.get("/api/v1/watchlist").json()["items"] == []
    assert api_client.get("/api/v1/portfolio").json()["holdings"] == []
    assert api_client.get(f"/api/v1/instruments/{PRICED_EQUITY}/notes").json()["items"] == []
    lenses = api_client.get(f"/api/v1/research/{PRICED_EQUITY}").json()["lenses"]
    assert all(lens["status"] == "EMPTY" for lens in lenses)


def test_j1_logout_revokes_access_to_every_protected_route(api_client: TestClient) -> None:
    """AC-2 / FR-2 / FR-3: after sign-out no protected route returns user data."""
    _register(api_client)
    _add_holding(api_client, PRICED_EQUITY, "1")
    _logout(api_client)

    for path in (
        "/api/v1/auth/me",
        "/api/v1/watchlist",
        "/api/v1/portfolio",
        f"/api/v1/instruments/{PRICED_EQUITY}",
        f"/api/v1/instruments/{PRICED_EQUITY}/notes",
        f"/api/v1/market-data/quotes/{PRICED_EQUITY}",
        f"/api/v1/research/{PRICED_EQUITY}",
    ):
        response = api_client.get(path)
        assert response.status_code == 401, f"{path} -> {response.status_code}"
        assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_full_cross_user_isolation_matrix(
    api_client: TestClient,
    db_session: Session,
) -> None:
    """NFR-5 / FR-3 / §16: User B may not reach any User A resource by ID."""
    # --- User A builds a complete workspace ---
    user_a = _register(api_client, prefix="s12-a")

    book = _add_holding(api_client, PRICED_EQUITY, "10", average_cost="100")
    a_holding_id = _holding_for(book, PRICED_EQUITY)["id"]
    a_portfolio_id = book["portfolio"]["id"]

    assert (
        api_client.post("/api/v1/watchlist/items", json={"symbol": PRICED_ETF}).status_code == 201
    )

    a_note_id = api_client.post(
        f"/api/v1/instruments/{PRICED_EQUITY}/notes",
        json={"body": "User A private thesis"},
    ).json()["id"]

    artifact = _ready_artifact(api_client, db_session)
    a_artifact_id = artifact["artifact_id"]
    a_evidence_id = artifact["evidence_ids"][0]

    _logout(api_client)

    # --- User B ---
    _register(api_client, prefix="s12-b")

    # B's own workspace is empty (no bleed-through).
    assert api_client.get("/api/v1/watchlist").json()["items"] == []
    assert api_client.get("/api/v1/portfolio").json()["holdings"] == []
    assert api_client.get(f"/api/v1/instruments/{PRICED_EQUITY}/notes").json()["items"] == []
    assert all(
        lens["status"] == "EMPTY"
        for lens in api_client.get(f"/api/v1/research/{PRICED_EQUITY}").json()["lenses"]
    )

    # B's portfolio is a different book.
    assert api_client.get("/api/v1/portfolio").json()["portfolio"]["id"] != a_portfolio_id

    # Direct reads of A's resources.
    for path in (
        f"/api/v1/notes/{a_note_id}",
        f"/api/v1/research/artifacts/{a_artifact_id}/evidence",
        f"/api/v1/evidence/{a_evidence_id}",
    ):
        response = api_client.get(path)
        assert response.status_code == 404, f"{path} leaked to User B"

    # Direct mutations of A's resources.
    assert (
        api_client.patch(f"/api/v1/notes/{a_note_id}", json={"body": "hijack"}).status_code == 404
    )
    assert api_client.delete(f"/api/v1/notes/{a_note_id}").status_code == 404
    assert (
        api_client.patch(
            f"/api/v1/portfolio/holdings/{a_holding_id}",
            json={"quantity": "999"},
        ).status_code
        == 404
    )
    assert api_client.delete(f"/api/v1/portfolio/holdings/{a_holding_id}").status_code == 404
    assert api_client.delete(f"/api/v1/watchlist/items/{PRICED_ETF}").status_code == 404, (
        "B must not be able to remove A's watchlist entry"
    )

    # --- A's data survived every attempt ---
    _logout(api_client)
    login_a = api_client.post(
        "/api/v1/auth/login",
        json={"email": user_a["email"], "password": PASSWORD},
    )
    assert login_a.status_code == 200
    restored = _holding_for(api_client.get("/api/v1/portfolio").json(), PRICED_EQUITY)
    assert Decimal(restored["quantity"]) == Decimal("10")
    assert api_client.get(f"/api/v1/notes/{a_note_id}").status_code == 200
    assert len(api_client.get("/api/v1/watchlist").json()["items"]) == 1


# ==========================================================================
# §13 — security regression and error leakage
# ==========================================================================


def test_unauthenticated_access_is_refused_everywhere(api_client: TestClient) -> None:
    """FR-3: every product route requires a session."""
    for method, path in (
        ("get", "/api/v1/watchlist"),
        ("get", "/api/v1/portfolio"),
        ("get", f"/api/v1/instruments/{PRICED_EQUITY}"),
        ("get", "/api/v1/instruments?query=AAPL"),
        ("get", f"/api/v1/research/{PRICED_EQUITY}"),
        ("get", f"/api/v1/instruments/{PRICED_EQUITY}/notes"),
        ("post", "/api/v1/watchlist/items"),
        ("post", "/api/v1/portfolio/holdings"),
    ):
        response = getattr(api_client, method)(path, **({"json": {}} if method == "post" else {}))
        assert response.status_code == 401, f"{method} {path} -> {response.status_code}"


def test_malformed_and_revoked_sessions_fail_closed(api_client: TestClient) -> None:
    """§13 authentication: garbage, revoked and absent cookies all deny."""
    _register(api_client)
    assert api_client.get("/api/v1/portfolio").status_code == 200

    # Revoked (logged-out) session token is not replayable.
    revoked = api_client.cookies.get(COOKIE)
    _logout(api_client)
    api_client.cookies.set(COOKIE, revoked or "x")
    assert api_client.get("/api/v1/portfolio").status_code == 401

    for malformed in ("", "not-a-token", "a.b.c", "\x00", "%s" % ("z" * 512)):
        api_client.cookies.clear()
        api_client.cookies.set(COOKIE, malformed)
        assert api_client.get("/api/v1/portfolio").status_code == 401


def test_invalid_credentials_do_not_disclose_account_existence(
    api_client: TestClient,
) -> None:
    """§13: wrong password and unknown account are indistinguishable."""
    account = _register(api_client)
    _logout(api_client)

    wrong_password = api_client.post(
        "/api/v1/auth/login",
        json={"email": account["email"], "password": "wrong-password-9"},
    )
    unknown_account = api_client.post(
        "/api/v1/auth/login",
        json={"email": f"ghost-{uuid4().hex[:8]}@example.com", "password": PASSWORD},
    )

    assert wrong_password.status_code == unknown_account.status_code == 401
    assert wrong_password.json() == unknown_account.json()


def test_csrf_rejects_cross_origin_mutation_with_session(api_client: TestClient) -> None:
    """§13 CSRF: evil Origin and Origin-less mutations fail closed; GET is safe."""
    _register(api_client)

    evil = api_client.post(
        "/api/v1/watchlist/items",
        json={"symbol": PRICED_EQUITY},
        headers={"Origin": "https://evil.example"},
    )
    assert evil.status_code == 403
    assert evil.json()["error"]["code"] == "CSRF_REJECTED"

    missing = api_client.post(
        "/api/v1/watchlist/items",
        json={"symbol": PRICED_EQUITY},
        headers={"Origin": ""},
    )
    assert missing.status_code == 403

    # Safe methods are unaffected.
    assert (
        api_client.get("/api/v1/watchlist", headers={"Origin": "https://evil.example"}).status_code
        == 200
    )

    # The valid Origin (client default) still works.
    assert (
        api_client.post("/api/v1/watchlist/items", json={"symbol": PRICED_EQUITY}).status_code
        == 201
    )


@pytest.mark.parametrize(
    "value",
    ["NaN", "Infinity", "-Infinity", "1e400", "9" * 40],
)
def test_input_abuse_on_numeric_fields_is_rejected(
    api_client: TestClient,
    value: str,
) -> None:
    """§13 input abuse: NaN/Infinity/oversized magnitudes never reach the kernel."""
    _register(api_client)
    response = api_client.post(
        "/api/v1/portfolio/holdings",
        json={"symbol": PRICED_EQUITY, "quantity": value},
    )
    assert response.status_code in {400, 422}, f"{value} -> {response.status_code}"


@pytest.mark.parametrize("bad_id", ["not-a-uuid", "../../etc/passwd", "0", "%00"])
def test_malformed_uuid_path_params_are_rejected(api_client: TestClient, bad_id: str) -> None:
    """§13 input abuse: malformed identifiers are refused, not coerced."""
    _register(api_client)
    for path in (
        f"/api/v1/notes/{bad_id}",
        f"/api/v1/portfolio/holdings/{bad_id}",
        f"/api/v1/evidence/{bad_id}",
        f"/api/v1/research/artifacts/{bad_id}/evidence",
    ):
        response = api_client.get(path) if "holdings" not in path else api_client.delete(path)
        assert response.status_code in {400, 404, 405, 422}, f"{path} -> {response.status_code}"


def test_error_responses_leak_no_internals(api_client: TestClient) -> None:
    """§13 error leakage: no stack traces, SQL, DSNs, paths or tokens."""
    _register(api_client)
    session_token = api_client.cookies.get(COOKIE) or ""

    responses = [
        api_client.get("/api/v1/instruments/ZZZZNOTREAL"),
        api_client.get("/api/v1/notes/not-a-uuid"),
        api_client.post("/api/v1/portfolio/holdings", json={"symbol": PRICED_EQUITY}),
        api_client.post("/api/v1/portfolio/holdings", json={"quantity": "NaN"}),
        api_client.get(f"/api/v1/evidence/{uuid4()}"),
    ]

    for response in responses:
        text = response.text
        lowered = text.lower()
        for leak in (
            "traceback",
            'file "/',
            "sqlalchemy",
            "psycopg",
            "select ",
            "postgresql://",
            "postgresql+psycopg",
            "session_secret",
            "argon2",
            "/users/",
            "site-packages",
        ):
            assert leak not in lowered, f"error response leaked {leak!r}: {text[:400]}"
        if session_token:
            assert session_token not in text

        # The envelope stays a stable contract.
        body = response.json()
        assert set(body) == {"error"}
        assert {"code", "message"} <= set(body["error"])


def test_instrument_search_rate_limit_enforced(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """§13 rate limiting: search is bounded per authenticated user.

    Stage 11 covered auth and research-generate limits; the search limit had no
    regression test until Stage 12.
    """
    monkeypatch.setenv("INSTRUMENT_SEARCH_RATE_LIMIT_ATTEMPTS", "3")
    monkeypatch.setenv("INSTRUMENT_SEARCH_RATE_LIMIT_WINDOW_SECONDS", "60")
    clear_settings_cache()
    reset_all_rate_limiters()
    get_settings.cache_clear()
    assert get_settings().instrument_search_rate_limit_attempts == 3

    _register(api_client)
    for _ in range(3):
        assert api_client.get("/api/v1/instruments", params={"query": "AAPL"}).status_code == 200

    limited = api_client.get("/api/v1/instruments", params={"query": "AAPL"})
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "RATE_LIMITED"

    # The limit is on search, not on unrelated reads.
    assert api_client.get("/api/v1/portfolio").status_code == 200

    clear_settings_cache()
    reset_all_rate_limiters()


def test_registration_rate_limit_enforced(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """§13 rate limiting: registration is bounded per client address."""
    monkeypatch.setenv("AUTH_RATE_LIMIT_ATTEMPTS", "2")
    monkeypatch.setenv("AUTH_RATE_LIMIT_WINDOW_SECONDS", "900")
    clear_settings_cache()
    reset_all_rate_limiters()
    get_settings.cache_clear()

    statuses = [
        api_client.post(
            "/api/v1/auth/register",
            json={"email": f"rl-{uuid4().hex[:8]}@example.com", "password": PASSWORD},
        ).status_code
        for _ in range(3)
    ]
    assert statuses[-1] == 429, statuses

    clear_settings_cache()
    reset_all_rate_limiters()


def test_security_headers_present_on_api_responses(api_client: TestClient) -> None:
    """NFR-4: baseline hardening headers are applied."""
    _register(api_client)
    headers = api_client.get("/api/v1/portfolio").headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert "content-security-policy" in headers
    assert "referrer-policy" in headers


def test_session_cookie_flags(api_client: TestClient) -> None:
    """NFR-4: the session cookie is httpOnly and not readable by scripts."""
    response = api_client.post(
        "/api/v1/auth/register",
        json={"email": f"cookie-{uuid4().hex[:8]}@example.com", "password": PASSWORD},
    )
    assert response.status_code == 201
    set_cookie = response.headers["set-cookie"].lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie
    # Body never carries the raw token.
    assert COOKIE not in response.text
