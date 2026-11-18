"""notes repository interfaces.

Implementations live under atlas.infrastructure.notes.
Cross-module imports must use published ports only.

Ownership is always scoped by authenticated user_id — never from a
client-supplied user identifier.
"""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from atlas.modules.notes.domain.models import NoteRecord


class NotesRepository(Protocol):
    """Read/write access to notes.notes for one user at a time."""

    def list_for_user(
        self,
        user_id: UUID,
        *,
        instrument_id: UUID | None = None,
    ) -> list[NoteRecord]:
        """Return notes owned by user_id, newest first.

        When instrument_id is set, restrict to that instrument.
        """
        ...

    def get_for_user(self, user_id: UUID, note_id: UUID) -> NoteRecord | None:
        """Return the note when owned by user_id, else None."""
        ...

    def create(
        self,
        user_id: UUID,
        instrument_id: UUID,
        body: str,
    ) -> NoteRecord:
        """Insert a private note owned by user_id."""
        ...

    def update_body(self, user_id: UUID, note_id: UUID, body: str) -> NoteRecord | None:
        """Update body for an owned note. None when not found / not owned."""
        ...

    def delete(self, user_id: UUID, note_id: UUID) -> bool:
        """Hard-delete an owned note. True if a row was removed."""
        ...
