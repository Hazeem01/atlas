"""SQLAlchemy NotesRepository (Stage 2 notes.notes)."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from atlas.infrastructure.persistence.models import Note
from atlas.modules.notes.domain.models import NoteRecord
from atlas.shared.time import utc_now


def _to_record(row: Note) -> NoteRecord:
    return NoteRecord(
        id=row.id,
        user_id=row.user_id,
        instrument_id=row.instrument_id,
        body=row.body,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class SqlAlchemyNotesRepository:
    """Per-user private notes store. Queries always filter by user_id."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def list_for_user(
        self,
        user_id: UUID,
        *,
        instrument_id: UUID | None = None,
    ) -> list[NoteRecord]:
        stmt = select(Note).where(Note.user_id == user_id)
        if instrument_id is not None:
            stmt = stmt.where(Note.instrument_id == instrument_id)
        stmt = stmt.order_by(Note.created_at.desc(), Note.id.desc())
        rows = self._session.execute(stmt).scalars().all()
        return [_to_record(row) for row in rows]

    def get_for_user(self, user_id: UUID, note_id: UUID) -> NoteRecord | None:
        stmt = select(Note).where(Note.user_id == user_id, Note.id == note_id)
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_record(row) if row is not None else None

    def create(
        self,
        user_id: UUID,
        instrument_id: UUID,
        body: str,
    ) -> NoteRecord:
        row = Note(user_id=user_id, instrument_id=instrument_id, body=body)
        self._session.add(row)
        self._session.flush()
        return _to_record(row)

    def update_body(self, user_id: UUID, note_id: UUID, body: str) -> NoteRecord | None:
        stmt = select(Note).where(Note.user_id == user_id, Note.id == note_id)
        row = self._session.execute(stmt).scalar_one_or_none()
        if row is None:
            return None
        row.body = body
        # Explicit touch so updated_at advances even when ORM onupdate is subtle.
        row.updated_at = utc_now()
        self._session.flush()
        return _to_record(row)

    def delete(self, user_id: UUID, note_id: UUID) -> bool:
        stmt = select(Note).where(Note.user_id == user_id, Note.id == note_id)
        row = self._session.execute(stmt).scalar_one_or_none()
        if row is None:
            return False
        self._session.delete(row)
        self._session.flush()
        return True
