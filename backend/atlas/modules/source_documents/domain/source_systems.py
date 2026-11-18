"""Authorised source_system vocabulary for source documents.

External document identifiers are always scoped by source_system. Accession
numbers and similar ids are never Atlas primary keys.
"""

from __future__ import annotations

from typing import Final

SOURCE_SYSTEM_SEC_EDGAR: Final = "SEC_EDGAR"

SOURCE_SYSTEMS: Final[frozenset[str]] = frozenset(
    {
        SOURCE_SYSTEM_SEC_EDGAR,
    }
)


class InvalidSourceSystemError(ValueError):
    """source_system is outside the authorised vocabulary."""

    def __init__(self, system: str) -> None:
        self.system = system
        super().__init__(f"Invalid source system: {system!r}")


def require_source_system(system: str) -> str:
    """Return ``system`` when authorised; else raise."""
    if system not in SOURCE_SYSTEMS:
        raise InvalidSourceSystemError(system)
    return system
