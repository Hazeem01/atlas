"""Issuer↔instrument link confirmation vocabulary.

PENDING links are explicit and confirmable but must never be treated as
authoritative research mappings. Only CONFIRMED links may later drive
issuer-scoped source selection.
"""

from __future__ import annotations

from typing import Final

CONFIRMATION_STATE_PENDING: Final = "PENDING"
CONFIRMATION_STATE_CONFIRMED: Final = "CONFIRMED"

CONFIRMATION_STATES: Final[frozenset[str]] = frozenset(
    {
        CONFIRMATION_STATE_PENDING,
        CONFIRMATION_STATE_CONFIRMED,
    }
)


class InvalidConfirmationStateError(ValueError):
    """Confirmation state is outside the closed vocabulary."""

    def __init__(self, state: str) -> None:
        self.state = state
        super().__init__(f"Invalid issuer-instrument confirmation state: {state!r}")


def require_confirmation_state(state: str) -> str:
    """Return ``state`` when it is in the closed vocabulary; else raise."""
    if state not in CONFIRMATION_STATES:
        raise InvalidConfirmationStateError(state)
    return state
