"""market_data provider and persistence interfaces (Tech Spec §15).

Domain and application code depend on these ports only — never on a vendor SDK.
D3 (production vendor / freshness cadence) remains open. The fixture adapter is
an explicit temporary engineering mechanism, not production market data.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import date, timedelta
from typing import Protocol
from uuid import UUID

from atlas.modules.market_data.domain.models import (
    PriceHistory,
    ProviderBar,
    ProviderHealth,
    ProviderInstrumentRef,
    ProviderQuote,
    Quote,
)


class MarketDataProvider(Protocol):
    """Replaceable market-data source (Tech Spec §15.1).

    Implementations return normalised Provider* types only. Vendor SDK payloads
    stay inside the adapter.
    """

    def search_symbols(self, query: str) -> list[ProviderInstrumentRef]:
        """Search provider universe hints (optional; Atlas prefers DB universe)."""
        ...

    def get_quote(self, vendor_symbol: str) -> ProviderQuote | None:
        """Latest delayed/EOD quote, or None when missing (never fabricate)."""
        ...

    def get_quotes(
        self,
        vendor_symbols: Sequence[str],
    ) -> Mapping[str, ProviderQuote | None]:
        """Batch quote retrieval — one logical operation for many instruments.

        Vendor-neutral by construction: an adapter whose vendor exposes a
        multi-symbol endpoint issues a single request; an adapter without one
        fans out internally (see ``fanout_quotes``). Callers must never loop
        ``get_quote`` per row, because metered providers charge per request.

        Returns a mapping keyed by the *requested* symbol. A key must be present
        for every requested symbol, with ``None`` meaning "no datapoint" — never
        a fabricated price. Provider outages raise ``ProviderUnavailableError``
        for the whole batch rather than silently returning ``None`` values.
        """
        ...

    def get_price_history(
        self,
        vendor_symbol: str,
        start: date,
        end: date,
    ) -> list[ProviderBar] | None:
        """Historical bars for [start, end], or None when unavailable."""
        ...

    def health(self) -> ProviderHealth:
        """Provider readiness for ops/tests (no credentials)."""
        ...


def fanout_quotes(
    get_one: Callable[[str], ProviderQuote | None],
    vendor_symbols: Sequence[str],
) -> dict[str, ProviderQuote | None]:
    """Compose a batch result from a single-symbol getter, de-duplicating input.

    For adapters whose vendor has no multi-symbol quote endpoint. It keeps the
    *contract* batched even when the transport is not, so application code never
    needs to know which shape the vendor offers.
    """
    return {symbol: get_one(symbol) for symbol in dict.fromkeys(vendor_symbols)}


class MarketDataStore(Protocol):
    """Persist normalised quotes/history into Stage 2 market_data tables."""

    def append_quote(self, quote: Quote) -> Quote:
        """Append a quote row (latest is a query, not an overwrite)."""
        ...

    def latest_quote(self, instrument_id: UUID) -> Quote | None:
        """Most recent persisted quote for the instrument, if any."""
        ...

    def latest_quotes(
        self,
        instrument_ids: Sequence[UUID],
        *,
        max_age: timedelta | None = None,
    ) -> Mapping[UUID, Quote]:
        """Most recent persisted quote per instrument, in one query.

        ``max_age`` filters on ``observed_at`` (when Atlas learned the price),
        not ``as_of`` (when the price was true), so the read-through cache TTL is
        independent of the vendor's delay labelling. Instruments with no
        qualifying row are simply absent from the mapping.
        """
        ...

    def upsert_history(self, history: PriceHistory) -> PriceHistory:
        """Upsert bars by (instrument, session_date, adjustment_policy, source)."""
        ...

    def get_history(
        self,
        instrument_id: UUID,
        start: date,
        end: date,
        *,
        adjustment_policy: str,
        source: str,
    ) -> PriceHistory | None:
        """Load persisted history for the labelled range, or None if empty."""
        ...
