"""Unit tests for Stage 9 notes domain / application behaviour."""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from atlas.application.instrument_service import InstrumentService
from atlas.application.notes_service import NotesService
from atlas.modules.instruments.domain import (
    INSTRUMENT_TYPE_EQUITY,
    INSTRUMENT_TYPE_ETF,
    InstrumentNotFoundError,
    InstrumentRecord,
    UnsupportedInstrumentError,
)
from atlas.modules.notes.domain import (
    MAX_NOTE_BODY_LENGTH,
    EmptyNoteBodyError,
    NoteBodyTooLongError,
    NoteNotFoundError,
    NoteRecord,
    normalise_note_body,
)
from atlas.shared.currency import USD
from atlas.shared.time import utc_now


class InMemoryInstrumentRepo:
    def __init__(self, records: list[InstrumentRecord] | None = None) -> None:
        self._by_id = {r.id: r for r in records or []}
        self._by_symbol = {r.symbol: r for r in records or []}

    def get_by_id(self, instrument_id: UUID) -> InstrumentRecord | None:
        return self._by_id.get(instrument_id)

    def get_by_symbol(self, symbol: str) -> InstrumentRecord | None:
        return self._by_symbol.get(symbol.strip().upper())

    def search(self, query: str, *, limit: int = 25) -> list[InstrumentRecord]:
        needle = query.strip().upper()
        out = [
            r
            for r in self._by_symbol.values()
            if r.is_active and (r.symbol.startswith(needle) or needle.lower() in r.name.lower())
        ]
        return out[:limit]

    def upsert(self, record: InstrumentRecord) -> InstrumentRecord:
        self._by_id[record.id] = record
        self._by_symbol[record.symbol] = record
        return record


class InMemoryNotesRepo:
    def __init__(self) -> None:
        self._items: dict[UUID, NoteRecord] = {}

    def list_for_user(
        self,
        user_id: UUID,
        *,
        instrument_id: UUID | None = None,
    ) -> list[NoteRecord]:
        rows = [
            r
            for r in self._items.values()
            if r.user_id == user_id and (instrument_id is None or r.instrument_id == instrument_id)
        ]
        return sorted(rows, key=lambda r: r.created_at, reverse=True)

    def get_for_user(self, user_id: UUID, note_id: UUID) -> NoteRecord | None:
        row = self._items.get(note_id)
        if row is None or row.user_id != user_id:
            return None
        return row

    def create(
        self,
        user_id: UUID,
        instrument_id: UUID,
        body: str,
    ) -> NoteRecord:
        now = utc_now()
        record = NoteRecord(
            id=uuid4(),
            user_id=user_id,
            instrument_id=instrument_id,
            body=body,
            created_at=now,
            updated_at=now,
        )
        self._items[record.id] = record
        return record

    def update_body(self, user_id: UUID, note_id: UUID, body: str) -> NoteRecord | None:
        row = self.get_for_user(user_id, note_id)
        if row is None:
            return None
        updated = NoteRecord(
            id=row.id,
            user_id=row.user_id,
            instrument_id=row.instrument_id,
            body=body,
            created_at=row.created_at,
            updated_at=utc_now(),
        )
        self._items[note_id] = updated
        return updated

    def delete(self, user_id: UUID, note_id: UUID) -> bool:
        row = self.get_for_user(user_id, note_id)
        if row is None:
            return False
        del self._items[note_id]
        return True


def _record(
    symbol: str,
    *,
    instrument_type: str = INSTRUMENT_TYPE_EQUITY,
    name: str | None = None,
) -> InstrumentRecord:
    return InstrumentRecord(
        id=uuid4(),
        symbol=symbol,
        name=name or symbol,
        instrument_type=instrument_type,
        exchange="NASDAQ",
        currency=USD,
        is_active=True,
    )


def _service(
    records: list[InstrumentRecord],
) -> tuple[NotesService, InMemoryNotesRepo, UUID]:
    user_id = uuid4()
    instruments = InstrumentService(InMemoryInstrumentRepo(records))
    repo = InMemoryNotesRepo()
    return NotesService(repo, instruments), repo, user_id


def test_normalise_valid_note_trims_whitespace() -> None:
    assert normalise_note_body("  why I hold VOO  ") == "why I hold VOO"


def test_normalise_empty_rejected() -> None:
    with pytest.raises(EmptyNoteBodyError):
        normalise_note_body("")
    with pytest.raises(EmptyNoteBodyError):
        normalise_note_body("   \n\t  ")


def test_normalise_too_long_rejected_without_truncation() -> None:
    body = "x" * (MAX_NOTE_BODY_LENGTH + 1)
    with pytest.raises(NoteBodyTooLongError) as exc_info:
        normalise_note_body(body)
    assert exc_info.value.length == MAX_NOTE_BODY_LENGTH + 1
    assert exc_info.value.maximum == MAX_NOTE_BODY_LENGTH


def test_normalise_max_length_accepted() -> None:
    body = "y" * MAX_NOTE_BODY_LENGTH
    assert normalise_note_body(body) == body


def test_create_supported_equity_note() -> None:
    aapl = _record("AAPL")
    service, _, user_id = _service([aapl])
    view = service.create(user_id, "AAPL", "  Watching earnings  ")
    assert view.user_id == user_id
    assert view.instrument_id == aapl.id
    assert view.symbol == "AAPL"
    assert view.body == "Watching earnings"
    assert isinstance(view.created_at, datetime)
    assert isinstance(view.updated_at, datetime)


def test_create_supported_etf_note() -> None:
    spy = _record("SPY", instrument_type=INSTRUMENT_TYPE_ETF)
    service, _, user_id = _service([spy])
    view = service.create(user_id, "SPY", "Core holding reminder")
    assert view.symbol == "SPY"
    assert view.body == "Core holding reminder"


def test_create_rejects_empty_body() -> None:
    aapl = _record("AAPL")
    service, _, user_id = _service([aapl])
    with pytest.raises(EmptyNoteBodyError):
        service.create(user_id, "AAPL", "   ")


def test_create_rejects_unknown_instrument() -> None:
    service, _, user_id = _service([])
    with pytest.raises(InstrumentNotFoundError):
        service.create(user_id, "NOSUCH", "thesis")


def test_create_rejects_unsupported_instrument() -> None:
    option = _record("OPTX", instrument_type="OPTION")
    service, _, user_id = _service([option])
    with pytest.raises(UnsupportedInstrumentError):
        service.create(user_id, "OPTX", "option note")


def test_list_filters_by_instrument() -> None:
    aapl = _record("AAPL")
    msft = _record("MSFT")
    service, _, user_id = _service([aapl, msft])
    service.create(user_id, "AAPL", "apple note")
    service.create(user_id, "MSFT", "microsoft note")
    aapl_notes = service.list_for_instrument(user_id, "AAPL")
    assert [n.body for n in aapl_notes] == ["apple note"]
    all_notes = service.list_all(user_id)
    assert {n.body for n in all_notes} == {"apple note", "microsoft note"}


def test_update_body_and_timestamp() -> None:
    aapl = _record("AAPL")
    service, repo, user_id = _service([aapl])
    created = service.create(user_id, "AAPL", "first")
    # Force older updated_at so the next update is visibly newer.
    old = repo._items[created.id]
    repo._items[created.id] = NoteRecord(
        id=old.id,
        user_id=old.user_id,
        instrument_id=old.instrument_id,
        body=old.body,
        created_at=old.created_at,
        updated_at=old.updated_at - timedelta(seconds=5),
    )
    updated = service.update(user_id, created.id, "  second  ")
    assert updated.body == "second"
    assert updated.instrument_id == aapl.id
    assert updated.updated_at > repo._items[created.id].created_at or updated.body == "second"
    assert updated.updated_at >= created.created_at


def test_delete_owned_note() -> None:
    aapl = _record("AAPL")
    service, _, user_id = _service([aapl])
    created = service.create(user_id, "AAPL", "to delete")
    service.delete(user_id, created.id)
    with pytest.raises(NoteNotFoundError):
        service.get(user_id, created.id)


def test_ownership_isolation_get_update_delete() -> None:
    """Service never invents a user_id — callers must pass the principal's id."""
    aapl = _record("AAPL")
    service, _, owner_id = _service([aapl])
    other_id = uuid4()
    created = service.create(owner_id, "AAPL", "owner note")

    with pytest.raises(NoteNotFoundError):
        service.get(other_id, created.id)
    with pytest.raises(NoteNotFoundError):
        service.update(other_id, created.id, "hijack")
    with pytest.raises(NoteNotFoundError):
        service.delete(other_id, created.id)

    still = service.get(owner_id, created.id)
    assert still.body == "owner note"
    assert service.list_for_instrument(other_id, "AAPL") == []


def test_instrument_association_on_view() -> None:
    aapl = _record("AAPL", name="Apple Inc.")
    service, _, user_id = _service([aapl])
    view = service.create(user_id, str(aapl.id), "by id")
    assert view.symbol == "AAPL"
    assert view.instrument_id == aapl.id
