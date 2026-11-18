"""Issuer domain errors."""

from __future__ import annotations

from uuid import UUID


class IssuerNotFoundError(Exception):
    """Unknown Atlas issuer id."""

    def __init__(self, issuer_id: UUID) -> None:
        self.issuer_id = issuer_id
        super().__init__(f"Issuer not found: {issuer_id}")


class IssuerInstrumentLinkNotFoundError(Exception):
    """No issuer↔instrument link exists for the given pair."""

    def __init__(self, issuer_id: UUID, instrument_id: UUID) -> None:
        self.issuer_id = issuer_id
        self.instrument_id = instrument_id
        super().__init__(f"Issuer-instrument link not found: {issuer_id} ↔ {instrument_id}")


class DuplicateIssuerIdentifierError(Exception):
    """External identifier already bound, or issuer already has that system."""

    def __init__(self, id_system: str, id_value: str, reason: str) -> None:
        self.id_system = id_system
        self.id_value = id_value
        self.reason = reason
        super().__init__(f"Duplicate issuer identifier {id_system!r}/{id_value!r}: {reason}")


class DuplicateIssuerInstrumentLinkError(Exception):
    """Issuer↔instrument link already exists."""

    def __init__(self, issuer_id: UUID, instrument_id: UUID) -> None:
        self.issuer_id = issuer_id
        self.instrument_id = instrument_id
        super().__init__(f"Issuer-instrument link already exists: {issuer_id} ↔ {instrument_id}")


class InvalidIssuerIdentifierError(ValueError):
    """External identifier value is blank or otherwise unusable."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(f"Invalid issuer identifier: {reason}")
