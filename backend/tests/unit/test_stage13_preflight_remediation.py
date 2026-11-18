"""Stage 13 pre-implementation remediation regressions.

Covers the pre-flight blockers that had to close before a metered provider could
be enabled: batch quote retrieval (PF-01), quote provenance on the round-trip
(PF-04), provider fault classification (PF-05), the cadence-aware freshness
policy (PF-06), the shared worker/API provider boundary (PF-10) and
provider-driven non-production labelling.

No vendor adapter, credential or outbound call is involved anywhere here.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from atlas.application.instrument_service import InstrumentService
from atlas.application.market_data_service import MarketDataService
from atlas.application.portfolio_service import PortfolioService
from atlas.application.watchlist_service import WatchlistService
from atlas.config import Settings
from atlas.infrastructure.market_data import (
    FixtureMarketDataProvider,
    UnsupportedMarketDataProviderError,
    create_market_data_provider,
    get_fixture_provider,
)
from atlas.modules.instruments.domain import INSTRUMENT_TYPE_EQUITY, InstrumentRecord
from atlas.modules.market_data.domain.errors import (
    InstrumentNotSupportedByProviderError,
    MalformedProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    QuoteUnavailableError,
)
from atlas.modules.market_data.domain.freshness import (
    DELAYED_EXPECTED_DELAY,
    MARKET_CLOSURE_ALLOWANCE,
    availability_for_as_of,
    classify_freshness,
)
from atlas.modules.market_data.domain.models import (
    FIXTURE_PROVIDER_SOURCE,
    PriceHistory,
    ProviderHealth,
    ProviderQuote,
    Quote,
)
from atlas.modules.watchlist.domain.models import WatchlistItemRecord
from atlas.shared.currency import USD
from atlas.shared.time import utc_now

# --- fakes -----------------------------------------------------------------


class InMemoryInstrumentRepo:
    def __init__(self, records: list[InstrumentRecord]) -> None:
        self._by_id = {r.id: r for r in records}
        self._by_symbol = {r.symbol: r for r in records}

    def get_by_id(self, instrument_id: UUID) -> InstrumentRecord | None:
        return self._by_id.get(instrument_id)

    def get_by_symbol(self, symbol: str) -> InstrumentRecord | None:
        return self._by_symbol.get(symbol.strip().upper())

    def search(self, query: str, *, limit: int = 25) -> list[InstrumentRecord]:
        return []

    def upsert(self, record: InstrumentRecord) -> InstrumentRecord:
        raise NotImplementedError

    def upsert_ingested(self, record: object, *, allow_create: bool = False) -> InstrumentRecord:
        raise NotImplementedError


class RecordingStore:
    """MarketDataStore fake that records appends and can serve cached reads."""

    def __init__(self) -> None:
        self.quotes: list[Quote] = []

    def append_quote(self, quote: Quote) -> Quote:
        self.quotes.append(quote)
        return quote

    def latest_quote(self, instrument_id: UUID) -> Quote | None:
        matches = [q for q in self.quotes if q.instrument_id == instrument_id]
        return matches[-1] if matches else None

    def latest_quotes(
        self,
        instrument_ids: Sequence[UUID],
        *,
        max_age: timedelta | None = None,
    ) -> Mapping[UUID, Quote]:
        wanted = set(instrument_ids)
        cutoff = utc_now() - max_age if max_age is not None else None
        out: dict[UUID, Quote] = {}
        for quote in self.quotes:
            if quote.instrument_id not in wanted:
                continue
            if cutoff is not None and quote.observed_at < cutoff:
                continue
            out[quote.instrument_id] = quote
        return out

    def upsert_history(self, history: PriceHistory) -> PriceHistory:
        return history

    def get_history(
        self,
        instrument_id: UUID,
        start: date,
        end: date,
        *,
        adjustment_policy: str,
        source: str,
    ) -> PriceHistory | None:
        return None


class CountingBatchProvider:
    """Provider with a native multi-symbol endpoint, counting operations."""

    def __init__(self) -> None:
        self.single_calls = 0
        self.batch_calls = 0
        self.batched_symbols: list[list[str]] = []

    def search_symbols(self, query: str) -> list[object]:
        return []

    def get_quote(self, vendor_symbol: str) -> ProviderQuote | None:
        self.single_calls += 1
        return self._quote(vendor_symbol)

    def get_quotes(
        self,
        vendor_symbols: Sequence[str],
    ) -> Mapping[str, ProviderQuote | None]:
        self.batch_calls += 1
        self.batched_symbols.append(list(vendor_symbols))
        return {symbol: self._quote(symbol) for symbol in vendor_symbols}

    def get_price_history(self, vendor_symbol: str, start: date, end: date) -> None:
        return None

    def health(self) -> ProviderHealth:
        return ProviderHealth(
            healthy=True,
            source="counting-test-provider",
            detail="test double",
            is_production=False,
        )

    @staticmethod
    def _quote(vendor_symbol: str) -> ProviderQuote | None:
        if vendor_symbol.startswith("NODATA"):
            return None
        return ProviderQuote(
            vendor_symbol=vendor_symbol,
            price=Decimal("100.00"),
            currency=USD,
            as_of=utc_now() - DELAYED_EXPECTED_DELAY,
            cadence="DELAYED",
            source="counting-test-provider",
        )


class InMemoryWatchlistRepo:
    def __init__(self, user_id: UUID, instrument_ids: list[UUID]) -> None:
        now = utc_now()
        self._items = [
            WatchlistItemRecord(
                id=uuid4(),
                user_id=user_id,
                instrument_id=instrument_id,
                created_at=now,
            )
            for instrument_id in instrument_ids
        ]

    def list_for_user(self, user_id: UUID) -> list[WatchlistItemRecord]:
        return [i for i in self._items if i.user_id == user_id]

    def add(self, user_id: UUID, instrument_id: UUID) -> WatchlistItemRecord:
        raise NotImplementedError

    def remove(self, user_id: UUID, instrument_id: UUID) -> bool:
        raise NotImplementedError

    def get_for_user(self, user_id: UUID, instrument_id: UUID) -> WatchlistItemRecord | None:
        return next(
            (i for i in self._items if i.user_id == user_id and i.instrument_id == instrument_id),
            None,
        )


class InMemoryPortfolioRepo:
    def __init__(self, user_id: UUID, instrument_ids: list[UUID]) -> None:
        from atlas.modules.portfolio.domain.models import HoldingRecord, PortfolioRecord

        now = utc_now()
        self._portfolio = PortfolioRecord(
            id=uuid4(),
            user_id=user_id,
            base_currency=USD,
            created_at=now,
            updated_at=now,
        )
        self._holdings = [
            HoldingRecord(
                id=uuid4(),
                portfolio_id=self._portfolio.id,
                instrument_id=instrument_id,
                quantity=Decimal("10"),
                average_cost=Decimal("90"),
                acquired_on=None,
                created_at=now,
                updated_at=now,
            )
            for instrument_id in instrument_ids
        ]

    def get_for_user(self, user_id: UUID) -> object:
        return self._portfolio

    def get_or_create_for_user(self, user_id: UUID) -> object:
        return self._portfolio

    def list_holdings(self, portfolio_id: UUID) -> list[object]:
        return list(self._holdings)

    def get_holding_for_user(self, user_id: UUID, holding_id: UUID) -> object:
        return None

    def add_holding(self, *args: object, **kwargs: object) -> object:
        raise NotImplementedError

    def update_holding(self, *args: object, **kwargs: object) -> object:
        raise NotImplementedError

    def delete_holding(self, user_id: UUID, holding_id: UUID) -> bool:
        return False


def _instrument(symbol: str) -> InstrumentRecord:
    return InstrumentRecord(
        id=uuid4(),
        symbol=symbol,
        name=f"{symbol} Test Instrument",
        instrument_type=INSTRUMENT_TYPE_EQUITY,
        exchange="NASDAQ",
        currency=USD,
        is_active=True,
    )


def _service(
    instruments: list[InstrumentRecord],
    provider: object,
    store: RecordingStore | None = None,
    *,
    quote_cache_ttl_seconds: int = 0,
) -> MarketDataService:
    return MarketDataService(
        InstrumentService(InMemoryInstrumentRepo(instruments)),  # type: ignore[arg-type]
        provider,  # type: ignore[arg-type]
        store or RecordingStore(),
        quote_cache_ttl_seconds=quote_cache_ttl_seconds,
    )


# --- PF-01: batch quote retrieval -----------------------------------------


def test_batch_quote_retrieval_uses_one_provider_operation() -> None:
    instruments = [_instrument(f"SYM{i}") for i in range(25)]
    provider = CountingBatchProvider()
    service = _service(instruments, provider)

    lookups = service.get_quotes_for_instruments(instruments)

    assert len(lookups) == 25
    assert provider.batch_calls == 1
    assert provider.single_calls == 0
    assert all(lookup.outcome == "RESOLVED" for lookup in lookups.values())


def test_batch_quote_retrieval_deduplicates_and_preserves_missing() -> None:
    present = _instrument("SYMA")
    missing = _instrument("NODATA1")
    provider = CountingBatchProvider()
    service = _service([present, missing], provider)

    lookups = service.get_quotes_for_instruments([present, missing, present])

    assert provider.batch_calls == 1
    assert provider.batched_symbols == [["SYMA", "NODATA1"]]
    assert lookups[present.id].outcome == "RESOLVED"
    assert lookups[missing.id].outcome == "MISSING"
    # Missing data must never be fabricated.
    assert lookups[missing.id].quote is None


def test_batch_quote_retrieval_reports_outage_without_fabricating() -> None:
    instruments = [_instrument("SYMA"), _instrument("SYMB")]
    provider = FixtureMarketDataProvider(fail_closed=True)
    service = _service(instruments, provider)

    lookups = service.get_quotes_for_instruments(instruments)

    assert {lookup.outcome for lookup in lookups.values()} == {"PROVIDER_UNAVAILABLE"}
    assert all(lookup.quote is None for lookup in lookups.values())


def test_fixture_provider_supports_the_batch_contract() -> None:
    provider = FixtureMarketDataProvider()
    provider.reset_call_counts()

    quotes = provider.get_quotes(["AAPL", "ZZNQ", "AAPL"])

    assert provider.batch_call_count == 1
    assert set(quotes) == {"AAPL", "ZZNQ"}
    assert quotes["AAPL"] is not None
    assert quotes["ZZNQ"] is None


def test_portfolio_read_does_not_call_provider_once_per_holding() -> None:
    instruments = [_instrument(f"SYM{i}") for i in range(30)]
    provider = CountingBatchProvider()
    user_id = uuid4()
    repo = InMemoryPortfolioRepo(user_id, [i.id for i in instruments])
    service = PortfolioService(
        repo,  # type: ignore[arg-type]
        InstrumentService(InMemoryInstrumentRepo(instruments)),  # type: ignore[arg-type]
        _service(instruments, provider),
    )

    view = service.get_portfolio(user_id)

    assert len(view.holdings) == 30
    assert provider.batch_calls == 1
    assert provider.single_calls == 0
    assert all(h.pricing_status == "PRICED" for h in view.holdings)


def test_watchlist_read_uses_the_batch_path() -> None:
    instruments = [_instrument(f"SYM{i}") for i in range(12)]
    provider = CountingBatchProvider()
    user_id = uuid4()
    service = WatchlistService(
        InMemoryWatchlistRepo(user_id, [i.id for i in instruments]),  # type: ignore[arg-type]
        InstrumentService(InMemoryInstrumentRepo(instruments)),  # type: ignore[arg-type]
        _service(instruments, provider),
    )

    entries = service.list_items(user_id)

    assert len(entries) == 12
    assert provider.batch_calls == 1
    assert provider.single_calls == 0


def test_read_through_cache_avoids_re_billing_the_provider() -> None:
    instruments = [_instrument("SYMA"), _instrument("SYMB")]
    provider = CountingBatchProvider()
    store = RecordingStore()
    service = _service(instruments, provider, store, quote_cache_ttl_seconds=60)

    service.get_quotes_for_instruments(instruments)
    service.get_quotes_for_instruments(instruments)

    assert provider.batch_calls == 1
    assert len(store.quotes) == 2


def test_read_through_cache_expires_by_observed_at() -> None:
    instrument = _instrument("SYMA")
    provider = CountingBatchProvider()
    store = RecordingStore()
    service = _service([instrument], provider, store, quote_cache_ttl_seconds=60)

    first = service.get_quote_for_instrument(instrument)
    # Age the only cached observation beyond the TTL.
    store.quotes = [
        Quote(
            instrument_id=first.instrument_id,
            symbol=first.symbol,
            price=first.price,
            currency=first.currency,
            as_of=first.as_of,
            observed_at=utc_now() - timedelta(minutes=5),
            source=first.source,
            is_delayed=first.is_delayed,
            cadence=first.cadence,
            availability=first.availability,
        )
    ]

    service.get_quote_for_instrument(instrument)

    assert provider.single_calls == 2


def test_cache_disabled_by_default() -> None:
    instrument = _instrument("SYMA")
    provider = CountingBatchProvider()
    store = RecordingStore()
    service = _service([instrument], provider, store)

    service.get_quote_for_instrument(instrument)
    service.get_quote_for_instrument(instrument)

    assert provider.single_calls == 2


# --- PF-04: quote provenance ----------------------------------------------


def test_quote_preserves_cadence_native_as_of_and_metadata() -> None:
    instrument = _instrument("AAPL")
    store = RecordingStore()
    service = _service([instrument], FixtureMarketDataProvider(), store)

    quote = service.get_quote_for_instrument(instrument)

    assert quote.cadence == "DELAYED"
    assert quote.provider_native_as_of is not None
    assert quote.provider_metadata is not None
    assert quote.provider_metadata["not_production"] is True
    # The value returned after persistence keeps the same provenance.
    assert store.quotes[0].provider_native_as_of == quote.provider_native_as_of
    assert store.quotes[0].cadence == quote.cadence


def test_quote_metadata_never_looks_like_a_credential() -> None:
    provider = FixtureMarketDataProvider()
    quote = provider.get_quote("AAPL")
    assert quote is not None and quote.metadata is not None
    blob = str(quote.metadata).lower()
    for forbidden in ("api_key", "apikey", "secret", "password", "token", "bearer"):
        assert forbidden not in blob


# --- PF-06: freshness policy ----------------------------------------------


def test_delayed_quote_at_expected_delay_is_not_stale() -> None:
    state = classify_freshness(
        cadence="DELAYED",
        as_of_age=DELAYED_EXPECTED_DELAY,
        has_quote=True,
    )
    assert state == "CURRENT"
    assert availability_for_as_of(utc_now() - DELAYED_EXPECTED_DELAY, "DELAYED") == "AVAILABLE"


def test_freshness_states_are_distinct_and_deterministic() -> None:
    assert (
        classify_freshness(cadence="DELAYED", as_of_age=timedelta(minutes=5), has_quote=True)
        == "CURRENT"
    )
    assert (
        classify_freshness(cadence="DELAYED", as_of_age=timedelta(hours=18), has_quote=True)
        == "LAGGING"
    )
    assert (
        classify_freshness(
            cadence="DELAYED",
            as_of_age=MARKET_CLOSURE_ALLOWANCE + timedelta(seconds=1),
            has_quote=True,
        )
        == "STALE"
    )
    assert classify_freshness(cadence="DELAYED", as_of_age=None, has_quote=False) == "MISSING"


def test_eod_quote_for_the_previous_session_is_current() -> None:
    assert (
        classify_freshness(cadence="EOD", as_of_age=timedelta(hours=20), has_quote=True)
        == "CURRENT"
    )
    # A delayed quote of the same age is only lagging, never current.
    assert classify_freshness(cadence="EOD", as_of_age=timedelta(days=6), has_quote=True) == "STALE"


def test_fourteen_day_old_quote_remains_stale() -> None:
    assert availability_for_as_of(utc_now() - timedelta(days=14), "DELAYED") == "STALE"
    assert availability_for_as_of(utc_now() - timedelta(days=14), "EOD") == "STALE"


# --- PF-05: provider error classification ---------------------------------


class _BrokenProvider(FixtureMarketDataProvider):
    def __init__(self, error: Exception) -> None:
        super().__init__()
        self._error = error

    def get_quote(self, vendor_symbol: str) -> ProviderQuote | None:
        raise self._error

    def get_quotes(
        self,
        vendor_symbols: Sequence[str],
    ) -> Mapping[str, ProviderQuote | None]:
        raise self._error


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (ValueError("price was 'n/a'"), MalformedProviderResponseError),
        (TypeError("NoneType is not subscriptable"), MalformedProviderResponseError),
        (KeyError("as_of"), MalformedProviderResponseError),
        (TimeoutError("read timed out"), ProviderTimeoutError),
        (ConnectionResetError("peer reset"), ProviderTimeoutError),
        (ProviderUnavailableError(), ProviderUnavailableError),
        (
            InstrumentNotSupportedByProviderError("SYMA"),
            InstrumentNotSupportedByProviderError,
        ),
        (RuntimeError("something odd"), ProviderUnavailableError),
    ],
)
def test_provider_faults_are_classified(raised: Exception, expected: type[Exception]) -> None:
    instrument = _instrument("SYMA")
    service = _service([instrument], _BrokenProvider(raised))
    with pytest.raises(expected):
        service.get_quote_for_instrument(instrument)


def test_malformed_payload_is_not_reported_as_an_outage() -> None:
    instrument = _instrument("SYMA")
    service = _service([instrument], _BrokenProvider(ValueError("price='n/a'")))
    with pytest.raises(MalformedProviderResponseError) as excinfo:
        service.get_quote_for_instrument(instrument)
    assert not isinstance(excinfo.value, ProviderUnavailableError)
    # No vendor payload text may reach the client-safe message.
    assert "n/a" not in excinfo.value.safe_message


def test_timeout_is_still_treated_as_unavailable_for_callers() -> None:
    instrument = _instrument("SYMA")
    service = _service([instrument], _BrokenProvider(TimeoutError()))
    with pytest.raises(ProviderUnavailableError):
        service.get_quote_for_instrument(instrument)


def test_missing_quote_remains_distinct_from_provider_faults() -> None:
    instrument = _instrument("ZZNQ")
    service = _service([instrument], FixtureMarketDataProvider())
    with pytest.raises(QuoteUnavailableError):
        service.get_quote_for_instrument(instrument)


# --- PF-10: shared provider construction ----------------------------------


def test_worker_and_api_share_one_provider_boundary() -> None:
    from atlas.api import deps

    settings = Settings(APP_ENV="test", MARKET_DATA_PROVIDER="fake")
    assert create_market_data_provider(settings) is get_fixture_provider()
    assert deps.get_market_data_provider(settings) is get_fixture_provider()
    assert deps.get_fixture_provider_for_tests() is get_fixture_provider()


def test_worker_pipeline_uses_the_configured_provider() -> None:
    import inspect

    from atlas import worker

    source = inspect.getsource(worker.build_pipeline)
    assert "create_market_data_provider" in source
    assert "FixtureMarketDataProvider(" not in source


def test_unknown_provider_name_fails_closed() -> None:
    settings = Settings(APP_ENV="test", MARKET_DATA_PROVIDER="some-vendor")
    with pytest.raises(UnsupportedMarketDataProviderError) as excinfo:
        create_market_data_provider(settings)
    assert "some-vendor" in excinfo.value.safe_message


# --- fixture labelling ----------------------------------------------------


def test_fixture_provider_declares_itself_non_production() -> None:
    info = _service([], FixtureMarketDataProvider()).provider_info()
    assert info.source == FIXTURE_PROVIDER_SOURCE
    assert info.is_production is False
    assert info.non_production_notice is not None
    assert "not production market data" in info.non_production_notice.lower()


def test_production_provider_does_not_inherit_a_fixture_warning() -> None:
    class ProductionShapedProvider(CountingBatchProvider):
        def health(self) -> ProviderHealth:
            return ProviderHealth(
                healthy=True,
                source="example-production-shape",
                detail="test double declaring production capability",
                is_production=True,
            )

    info = _service([], ProductionShapedProvider()).provider_info()
    assert info.is_production is True
    assert info.non_production_notice is None


def test_fail_closed_fixture_still_labelled_non_production() -> None:
    info = _service([], FixtureMarketDataProvider(fail_closed=True)).provider_info()
    assert info.healthy is False
    assert info.is_production is False
    assert info.non_production_notice is not None
