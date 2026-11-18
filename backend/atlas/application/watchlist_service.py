"""Watchlist application service — ownership, eligibility, quote enrichment.

Identity always comes from the authenticated principal's user_id.
Instrument eligibility is delegated to InstrumentService (EQUITY/ETF only).
Quotes are joined at read time via MarketDataService — never fabricated.
"""

from __future__ import annotations

from uuid import UUID

from atlas.application.instrument_service import InstrumentService
from atlas.application.market_data_service import MarketDataService
from atlas.modules.instruments.domain.models import InstrumentRecord
from atlas.modules.market_data.domain.models import Quote
from atlas.modules.watchlist.domain.errors import WatchlistItemNotFoundError
from atlas.modules.watchlist.domain.models import WatchlistEntryView, WatchlistItemRecord
from atlas.modules.watchlist.ports import WatchlistRepository


class WatchlistService:
    """Per-user watchlist CRUD with instrument validation and quote enrichment."""

    def __init__(
        self,
        repository: WatchlistRepository,
        instruments: InstrumentService,
        market_data: MarketDataService,
    ) -> None:
        self._repository = repository
        self._instruments = instruments
        self._market_data = market_data

    def list_items(self, user_id: UUID) -> list[WatchlistEntryView]:
        """List the authenticated user's watchlist with quote summaries.

        Quotes for the whole list are resolved in one provider operation so a
        metered provider is not billed once per watched instrument.
        """
        items = self._repository.list_for_user(user_id)
        if not items:
            return []
        records = {
            item.instrument_id: self._instruments.get_by_id(item.instrument_id) for item in items
        }
        lookups = self._market_data.get_quotes_for_instruments(list(records.values()))
        views: list[WatchlistEntryView] = []
        for item in items:
            record = records[item.instrument_id]
            lookup = lookups.get(item.instrument_id)
            views.append(
                self._view(
                    item,
                    record,
                    lookup.quote if lookup is not None else None,
                )
            )
        return views

    def add(self, user_id: UUID, id_or_symbol: str) -> WatchlistEntryView:
        """Add a supported instrument. Raises instrument/duplicate domain errors."""
        instrument = self._instruments.get_by_id_or_symbol(id_or_symbol)
        record = self._repository.add(user_id, instrument.id)
        return self._enrich(record, instrument=instrument)

    def remove(self, user_id: UUID, id_or_symbol: str) -> None:
        """Remove membership for the authenticated user only.

        Resolves instrument identity first so unknown tickers surface as
        NOT_IN_UNIVERSE. Cross-user rows are invisible (404 via ownership filter).
        """
        instrument = self._instruments.get_by_id_or_symbol(id_or_symbol)
        removed = self._repository.remove(user_id, instrument.id)
        if not removed:
            raise WatchlistItemNotFoundError(instrument.id)

    def contains(self, user_id: UUID, id_or_symbol: str) -> bool:
        """True when the authenticated user already watches the instrument."""
        instrument = self._instruments.get_by_id_or_symbol(id_or_symbol)
        return self._repository.get_for_user(user_id, instrument.id) is not None

    def _enrich(
        self,
        item: WatchlistItemRecord,
        *,
        instrument: InstrumentRecord | None = None,
    ) -> WatchlistEntryView:
        """Single-entry enrichment (add). List reads use the batch path."""
        record = instrument or self._instruments.get_by_id(item.instrument_id)
        quote = self._market_data.try_quote_for_instrument(record)
        return self._view(item, record, quote)

    @staticmethod
    def _view(
        item: WatchlistItemRecord,
        record: InstrumentRecord,
        quote: Quote | None,
    ) -> WatchlistEntryView:
        return WatchlistEntryView(
            id=item.id,
            user_id=item.user_id,
            instrument_id=record.id,
            symbol=record.symbol,
            name=record.name,
            instrument_type=record.instrument_type,
            created_at=item.created_at,
            quote=quote,
        )
