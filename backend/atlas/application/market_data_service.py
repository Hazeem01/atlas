"""Market-data application orchestration (Stage 4).

Depends on MarketDataProvider + MarketDataStore ports only. Replacing the
fixture adapter with a production vendor (after D3) must not require changes
to portfolio, research, Evidence, instrument identity, or calculation modules.

Cost discipline: metered providers charge per request, so every multi-instrument
read goes through :meth:`get_quotes_for_instruments`, which performs exactly one
provider operation regardless of how many instruments are requested. Callers
must not loop over :meth:`get_quote_for_instrument`.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from datetime import date, timedelta
from uuid import UUID

from atlas.application.instrument_service import InstrumentService
from atlas.modules.instruments.domain.models import InstrumentRecord
from atlas.modules.market_data.domain.errors import (
    HistoryUnavailableError,
    InstrumentNotSupportedByProviderError,
    MalformedProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    QuoteUnavailableError,
)
from atlas.modules.market_data.domain.freshness import (
    availability_for_as_of,
    is_delayed_cadence,
)
from atlas.modules.market_data.domain.models import (
    DEFAULT_ADJUSTMENT_POLICY,
    NON_PRODUCTION_MARKET_DATA_NOTICE,
    HistoryPoint,
    MarketDataProviderInfo,
    PriceHistory,
    ProviderQuote,
    Quote,
    QuoteLookup,
)
from atlas.modules.market_data.ports import MarketDataProvider, MarketDataStore
from atlas.shared.time import utc_now

logger = logging.getLogger(__name__)

# Exception types that mean "the provider answered, but we could not normalise
# what it said". These are data faults, not outages, and must not be reported as
# provider downtime (pre-flight PF-05).
_MALFORMED_PAYLOAD_ERRORS = (
    ArithmeticError,
    AttributeError,
    LookupError,
    TypeError,
    ValueError,
)

# Exception types that mean "we could not complete the conversation".
_TRANSPORT_ERRORS = (TimeoutError, OSError)


class MarketDataService:
    """Fetch normalised quotes/history via the provider port and persist them."""

    def __init__(
        self,
        instruments: InstrumentService,
        provider: MarketDataProvider,
        store: MarketDataStore,
        *,
        persist: bool = True,
        quote_cache_ttl_seconds: int = 0,
    ) -> None:
        """Configure the service.

        ``quote_cache_ttl_seconds`` enables a read-through cache over the
        existing ``market_data.market_quotes`` table: a persisted quote whose
        ``observed_at`` is within the TTL is reused instead of re-billing the
        provider. TTL is measured against ``observed_at`` (when Atlas learned the
        price), never against ``as_of`` (the vendor's timestamp), so cadence
        labelling stays truthful. ``0`` disables the cache entirely. There is no
        explicit invalidation: entries expire by age only, and a new fetch always
        appends a newer row, so the newest row within the TTL always wins.
        """
        self._instruments = instruments
        self._provider = provider
        self._store = store
        self._persist = persist
        self._quote_cache_ttl = (
            timedelta(seconds=quote_cache_ttl_seconds) if quote_cache_ttl_seconds > 0 else None
        )

    def get_quote(self, id_or_symbol: str) -> Quote:
        instrument = self._instruments.get_by_id_or_symbol(id_or_symbol)
        return self.get_quote_for_instrument(instrument)

    def get_quote_for_instrument(self, instrument: InstrumentRecord) -> Quote:
        """Single-instrument quote. Use the batch API for multi-instrument reads."""
        cached = self._cached_quotes([instrument.id]).get(instrument.id)
        if cached is not None:
            return cached

        provider_quote = self._call_provider(
            lambda: self._provider.get_quote(instrument.symbol),
            key=instrument.symbol,
        )
        if provider_quote is None:
            raise QuoteUnavailableError(instrument.symbol)
        return self._store_quote(self._to_quote(instrument, provider_quote))

    def get_quotes_for_instruments(
        self,
        instruments: Sequence[InstrumentRecord],
    ) -> dict[UUID, QuoteLookup]:
        """Resolve quotes for many instruments using one provider operation.

        Never raises for provider outages: the outage is reported per instrument
        as ``PROVIDER_UNAVAILABLE`` so a portfolio or watchlist still renders with
        prices marked missing rather than fabricated. Missing datapoints are
        reported as ``MISSING``.
        """
        unique: dict[UUID, InstrumentRecord] = {}
        for instrument in instruments:
            unique.setdefault(instrument.id, instrument)
        if not unique:
            return {}

        results: dict[UUID, QuoteLookup] = {}
        cached = self._cached_quotes(list(unique))
        for instrument_id, quote in cached.items():
            results[instrument_id] = QuoteLookup(
                instrument_id=instrument_id,
                symbol=unique[instrument_id].symbol,
                outcome="RESOLVED",
                quote=quote,
            )

        outstanding = [record for record in unique.values() if record.id not in results]
        if not outstanding:
            return results

        symbols = [record.symbol for record in outstanding]
        try:
            provider_quotes = self._call_provider(
                lambda: self._provider.get_quotes(symbols),
                key=",".join(symbols),
            )
        except ProviderUnavailableError:
            for record in outstanding:
                results[record.id] = QuoteLookup(
                    instrument_id=record.id,
                    symbol=record.symbol,
                    outcome="PROVIDER_UNAVAILABLE",
                )
            return results

        for record in outstanding:
            provider_quote = provider_quotes.get(record.symbol)
            if provider_quote is None:
                results[record.id] = QuoteLookup(
                    instrument_id=record.id,
                    symbol=record.symbol,
                    outcome="MISSING",
                )
                continue
            results[record.id] = QuoteLookup(
                instrument_id=record.id,
                symbol=record.symbol,
                outcome="RESOLVED",
                quote=self._store_quote(self._to_quote(record, provider_quote)),
            )
        return results

    def get_history(
        self,
        id_or_symbol: str,
        start: date,
        end: date,
    ) -> PriceHistory:
        instrument = self._instruments.get_by_id_or_symbol(id_or_symbol)
        return self.get_history_for_instrument(instrument, start, end)

    def get_history_for_instrument(
        self,
        instrument: InstrumentRecord,
        start: date,
        end: date,
    ) -> PriceHistory:
        bars = self._call_provider(
            lambda: self._provider.get_price_history(instrument.symbol, start, end),
            key=instrument.symbol,
        )

        if bars is None or len(bars) == 0:
            raise HistoryUnavailableError(instrument.symbol)

        # All bars from one provider call share adjustment_policy + source.
        first = bars[0]
        points = tuple(
            HistoryPoint(
                session_date=bar.session_date,
                close=bar.close,
                open=bar.open,
                high=bar.high,
                low=bar.low,
                volume=bar.volume,
            )
            for bar in bars
        )
        history = PriceHistory(
            instrument_id=instrument.id,
            symbol=instrument.symbol,
            currency=first.currency,
            adjustment_policy=first.adjustment_policy,
            source=first.source,
            range_start=start,
            range_end=end,
            points=points,
        )
        if self._persist:
            return self._store.upsert_history(history)
        return history

    def try_quote_for_instrument(self, instrument: InstrumentRecord) -> Quote | None:
        """Return quote or None when missing; re-raise provider outages."""
        try:
            return self.get_quote_for_instrument(instrument)
        except QuoteUnavailableError:
            return None

    def provider_info(self) -> MarketDataProviderInfo:
        """Provider source/capability metadata (no credentials).

        Drives the non-production data warning: the notice is present only while
        the selected adapter declares itself non-production, so a future real
        adapter cannot inherit fixture warnings.
        """
        health = self._provider.health()
        return MarketDataProviderInfo(
            source=health.source,
            healthy=health.healthy,
            is_production=health.is_production,
            non_production_notice=(
                None if health.is_production else NON_PRODUCTION_MARKET_DATA_NOTICE
            ),
        )

    def provider_source_label(self) -> str:
        return self._provider.health().source

    def default_adjustment_policy(self) -> str:
        return DEFAULT_ADJUSTMENT_POLICY

    # --- internals ---------------------------------------------------------

    def _to_quote(self, instrument: InstrumentRecord, provider_quote: ProviderQuote) -> Quote:
        return Quote(
            instrument_id=instrument.id,
            symbol=instrument.symbol,
            price=provider_quote.price,
            currency=provider_quote.currency,
            as_of=provider_quote.as_of,
            observed_at=utc_now(),
            source=provider_quote.source,
            is_delayed=is_delayed_cadence(provider_quote.cadence),
            cadence=provider_quote.cadence,
            availability=availability_for_as_of(provider_quote.as_of, provider_quote.cadence),
            provider_native_as_of=provider_quote.provider_native_as_of,
            provider_metadata=provider_quote.metadata,
        )

    def _store_quote(self, quote: Quote) -> Quote:
        if not self._persist:
            return quote
        return self._store.append_quote(quote)

    def _cached_quotes(self, instrument_ids: Sequence[UUID]) -> Mapping[UUID, Quote]:
        if self._quote_cache_ttl is None or not instrument_ids:
            return {}
        return self._store.latest_quotes(instrument_ids, max_age=self._quote_cache_ttl)

    def _call_provider[T](self, call: Callable[[], T], *, key: str) -> T:
        """Invoke the provider port with explicit fault classification.

        Never lets a vendor payload, URL or credential escape: only the fixed
        safe messages defined on the error classes reach a caller, and logs
        record the exception *type* rather than its message.
        """
        try:
            return call()
        except (
            ProviderUnavailableError,
            MalformedProviderResponseError,
            InstrumentNotSupportedByProviderError,
        ):
            raise
        except _TRANSPORT_ERRORS as exc:
            self._log_provider_fault("transport failure", key, exc)
            raise ProviderTimeoutError from exc
        except _MALFORMED_PAYLOAD_ERRORS as exc:
            self._log_provider_fault("unusable payload", key, exc)
            raise MalformedProviderResponseError from exc
        except Exception as exc:
            # Last resort: an unclassifiable fault is treated as an outage rather
            # than surfacing internal detail to the caller.
            self._log_provider_fault("unclassified failure", key, exc)
            raise ProviderUnavailableError from exc

    @staticmethod
    def _log_provider_fault(kind: str, key: str, exc: BaseException) -> None:
        logger.warning(
            "market-data provider %s (error_type=%s, instruments=%d)",
            kind,
            type(exc).__name__,
            len(key.split(",")) if key else 0,
        )
