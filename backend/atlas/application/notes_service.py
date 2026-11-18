"""Notes application service — ownership, validation, instrument association.

Identity always comes from the authenticated principal's user_id.
Instrument eligibility is delegated to InstrumentService (EQUITY/ETF only).

Notes are never sent to ResearchProvider, LLMs, Predictions, or Decisions.
"""

from __future__ import annotations

from uuid import UUID

from atlas.application.instrument_service import InstrumentService
from atlas.modules.instruments.domain.models import InstrumentRecord
from atlas.modules.notes.domain.body import normalise_note_body
from atlas.modules.notes.domain.errors import NoteNotFoundError
from atlas.modules.notes.domain.models import NoteRecord, NoteView
from atlas.modules.notes.ports import NotesRepository


class NotesService:
    """Per-user private ticker notes CRUD with instrument validation."""

    def __init__(
        self,
        repository: NotesRepository,
        instruments: InstrumentService,
    ) -> None:
        self._repository = repository
        self._instruments = instruments

    def list_for_instrument(self, user_id: UUID, id_or_symbol: str) -> list[NoteView]:
        """List the authenticated user's notes for a supported instrument."""
        instrument = self._instruments.get_by_id_or_symbol(id_or_symbol)
        records = self._repository.list_for_user(
            user_id,
            instrument_id=instrument.id,
        )
        return [self._to_view(record, instrument=instrument) for record in records]

    def list_all(self, user_id: UUID) -> list[NoteView]:
        """List all notes owned by the authenticated user (newest first)."""
        records = self._repository.list_for_user(user_id)
        return [self._to_view(record) for record in records]

    def get(self, user_id: UUID, note_id: UUID) -> NoteView:
        """Retrieve one owned note. Cross-user / missing → NoteNotFoundError."""
        record = self._repository.get_for_user(user_id, note_id)
        if record is None:
            raise NoteNotFoundError(note_id)
        return self._to_view(record)

    def create(self, user_id: UUID, id_or_symbol: str, body: str) -> NoteView:
        """Create a private note on a supported instrument."""
        normalised = normalise_note_body(body)
        instrument = self._instruments.get_by_id_or_symbol(id_or_symbol)
        record = self._repository.create(user_id, instrument.id, normalised)
        return self._to_view(record, instrument=instrument)

    def update(self, user_id: UUID, note_id: UUID, body: str) -> NoteView:
        """Update note body for the authenticated owner only.

        Ownership and instrument association are immutable.
        """
        normalised = normalise_note_body(body)
        record = self._repository.update_body(user_id, note_id, normalised)
        if record is None:
            raise NoteNotFoundError(note_id)
        return self._to_view(record)

    def delete(self, user_id: UUID, note_id: UUID) -> None:
        """Hard-delete an owned note. Cross-user / missing → NoteNotFoundError."""
        deleted = self._repository.delete(user_id, note_id)
        if not deleted:
            raise NoteNotFoundError(note_id)

    def _to_view(
        self,
        record: NoteRecord,
        *,
        instrument: InstrumentRecord | None = None,
    ) -> NoteView:
        resolved = instrument or self._instruments.get_by_id(record.instrument_id)
        return NoteView(
            id=record.id,
            user_id=record.user_id,
            instrument_id=record.instrument_id,
            symbol=resolved.symbol,
            body=record.body,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )
