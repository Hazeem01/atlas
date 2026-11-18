"""Instrument application service — discovery and eligibility (Stage 4).

Does not call market-data vendors. Quote enrichment is composed at the API
layer via MarketDataService so portfolio/research stay vendor-agnostic.
"""

from __future__ import annotations

from uuid import UUID

from atlas.modules.instruments.domain.errors import (
    InstrumentNotFoundError,
    UnsupportedInstrumentError,
)
from atlas.modules.instruments.domain.instrument_type import is_enabled_instrument_type
from atlas.modules.instruments.domain.models import (
    InstrumentIngestionRecord,
    InstrumentRecord,
)
from atlas.modules.instruments.ports import InstrumentRepository


class InstrumentService:
    """Retrieve and search supported instruments; reject unsupported classes."""

    def __init__(self, instruments: InstrumentRepository) -> None:
        self._instruments = instruments

    def get_by_id(self, instrument_id: UUID) -> InstrumentRecord:
        record = self._instruments.get_by_id(instrument_id)
        if record is None:
            raise InstrumentNotFoundError(str(instrument_id))
        self._require_supported(record)
        return record

    def get_by_symbol(self, symbol: str) -> InstrumentRecord:
        key = symbol.strip().upper()
        if not key or "\x00" in key or any(ord(ch) < 32 for ch in key):
            raise InstrumentNotFoundError(symbol)
        if len(key) > 32:
            raise InstrumentNotFoundError(key)
        record = self._instruments.get_by_symbol(key)
        if record is None:
            raise InstrumentNotFoundError(key)
        self._require_supported(record)
        return record

    def get_by_id_or_symbol(self, id_or_symbol: str) -> InstrumentRecord:
        """Resolve UUID or ticker. Unknown → InstrumentNotFoundError."""
        key = id_or_symbol.strip()
        if not key or "\x00" in key:
            raise InstrumentNotFoundError(id_or_symbol)
        try:
            return self.get_by_id(UUID(key))
        except (ValueError, InstrumentNotFoundError):
            pass
        return self.get_by_symbol(key)

    def ingest(
        self,
        record: InstrumentIngestionRecord,
        *,
        allow_create: bool = False,
    ) -> InstrumentRecord:
        """Apply reference data under the fail-closed identity contract (D18).

        The canonical Atlas UUID stays authoritative. An ambiguous update — an
        unknown symbol with no canonical id, which could be a new listing or a
        rename — is rejected so it can be quarantined and resolved deliberately,
        rather than silently creating a second instrument that splits holdings,
        watchlist entries, notes, quotes, history, research and Evidence.

        ``allow_create`` is for authoritative universe loads (e.g. fixture
        seeding), never for opportunistic writes on a read path.
        """
        return self._instruments.upsert_ingested(record, allow_create=allow_create)

    def search(self, query: str, *, limit: int = 25) -> list[InstrumentRecord]:
        """Search active instruments; exclude unsupported types from results."""
        cleaned = query.strip()
        if not cleaned or "\x00" in cleaned:
            return []
        results = self._instruments.search(cleaned, limit=limit)
        return [r for r in results if is_enabled_instrument_type(r.instrument_type)]

    @staticmethod
    def _require_supported(record: InstrumentRecord) -> None:
        if not is_enabled_instrument_type(record.instrument_type):
            raise UnsupportedInstrumentError(record.symbol, record.instrument_type)
