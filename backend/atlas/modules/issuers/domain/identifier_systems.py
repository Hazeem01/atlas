"""External issuer-identifier systems.

Atlas issuer identity is always the surrogate UUID. Values such as SEC CIK are
source-scoped natural keys stored as opaque strings — never primary keys.
"""

from __future__ import annotations

from typing import Final

IDENTIFIER_SYSTEM_SEC_CIK: Final = "SEC_CIK"

IDENTIFIER_SYSTEMS: Final[frozenset[str]] = frozenset(
    {
        IDENTIFIER_SYSTEM_SEC_CIK,
    }
)


class InvalidIssuerIdentifierSystemError(ValueError):
    """Identifier system is outside the authorised vocabulary."""

    def __init__(self, system: str) -> None:
        self.system = system
        super().__init__(f"Invalid issuer identifier system: {system!r}")


def require_identifier_system(system: str) -> str:
    """Return ``system`` when authorised; else raise."""
    if system not in IDENTIFIER_SYSTEMS:
        raise InvalidIssuerIdentifierSystemError(system)
    return system
