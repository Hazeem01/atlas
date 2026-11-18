"""instruments repository interfaces.

Implementations live under atlas.infrastructure.instruments.
Cross-module imports must use published ports only.

Instrument identity uses Stage 2 surrogate UUIDs. D18 remains open — do not
treat ticker uniqueness as a permanent multi-asset identifier strategy.
"""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from atlas.modules.instruments.domain.models import (
    InstrumentIngestionRecord,
    InstrumentRecord,
)


class InstrumentRepository(Protocol):
    """Read/write access to the instruments table (canonical identity store)."""

    def get_by_id(self, instrument_id: UUID) -> InstrumentRecord | None:
        """Return instrument by surrogate id, or None if absent."""
        ...

    def get_by_symbol(self, symbol: str) -> InstrumentRecord | None:
        """Return instrument by uppercase ticker, or None if absent."""
        ...

    def search(self, query: str, *, limit: int = 25) -> list[InstrumentRecord]:
        """Search active instruments by symbol prefix or name substring."""
        ...

    def upsert(self, record: InstrumentRecord) -> InstrumentRecord:
        """Insert or update, resolving identity by canonical id first.

        Fails closed with ``InstrumentIdentityConflictError`` if the record's
        symbol already belongs to a different canonical id. Caller enforces the
        v0.1 type allow-list.
        """
        ...

    def upsert_ingested(
        self,
        record: InstrumentIngestionRecord,
        *,
        allow_create: bool = False,
    ) -> InstrumentRecord:
        """Apply an ingestion record under the fail-closed identity contract.

        - ``canonical_id`` present and known → update that instrument in place,
          including an authorised ticker rename.
        - ``canonical_id`` absent, symbol known → update in place; identity is
          never re-issued.
        - ``canonical_id`` absent, symbol unknown → create only when
          ``allow_create`` is set; otherwise raise
          ``InstrumentIdentityUnresolvedError`` so the record is quarantined.
        - Any attempt to take a symbol owned by another canonical id raises
          ``InstrumentIdentityConflictError``.
        """
        ...
