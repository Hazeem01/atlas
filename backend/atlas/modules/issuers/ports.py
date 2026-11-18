"""issuers repository interfaces.

Implementations live under atlas.infrastructure.issuers.
Cross-module imports must use published ports only.

No public HTTP API is required for this boundary; the port exists so future
filings ingestion can resolve CONFIRMED issuer↔instrument mappings without
treating ticker or CIK as Atlas identity.
"""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from atlas.modules.issuers.domain.models import (
    IssuerIdentifierRecord,
    IssuerInstrumentLinkRecord,
    IssuerRecord,
)


class IssuerRepository(Protocol):
    """Persist Atlas issuer identity, external identifiers, and instrument links."""

    def create_issuer(self, *, name: str) -> IssuerRecord:
        """Insert a new Atlas issuer. Name is display metadata, not identity."""
        ...

    def get_by_id(self, issuer_id: UUID) -> IssuerRecord | None:
        """Return issuer by Atlas UUID, or None if absent."""
        ...

    def add_identifier(
        self,
        *,
        issuer_id: UUID,
        id_system: str,
        id_value: str,
    ) -> IssuerIdentifierRecord:
        """Attach an external identifier. Fails closed on uniqueness conflicts."""
        ...

    def get_identifier(
        self,
        *,
        id_system: str,
        id_value: str,
    ) -> IssuerIdentifierRecord | None:
        """Resolve an external identifier to its Atlas issuer binding."""
        ...

    def link_instrument(
        self,
        *,
        issuer_id: UUID,
        instrument_id: UUID,
        confirmation_state: str = "PENDING",
    ) -> IssuerInstrumentLinkRecord:
        """Create an explicit issuer↔instrument link.

        Does not infer links from ticker or name. Default state is PENDING.
        """
        ...

    def confirm_link(
        self,
        *,
        issuer_id: UUID,
        instrument_id: UUID,
    ) -> IssuerInstrumentLinkRecord:
        """Promote a link to CONFIRMED via an explicit authorised action."""
        ...

    def get_link(
        self,
        *,
        issuer_id: UUID,
        instrument_id: UUID,
    ) -> IssuerInstrumentLinkRecord | None:
        """Return the link row if present."""
        ...

    def list_links_for_issuer(
        self,
        issuer_id: UUID,
        *,
        confirmed_only: bool = False,
    ) -> list[IssuerInstrumentLinkRecord]:
        """List links for an issuer. When confirmed_only, omit PENDING rows."""
        ...

    def list_confirmed_issuers_for_instrument(
        self,
        instrument_id: UUID,
    ) -> list[IssuerRecord]:
        """Issuers with a CONFIRMED link to the instrument (authoritative set)."""
        ...
