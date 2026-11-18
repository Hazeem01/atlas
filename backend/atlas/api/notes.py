"""Notes HTTP routes (Tech Spec §14.2 /notes).

All endpoints require authentication. Ownership is derived exclusively from
the verified session principal — never from a client-supplied user_id.

Notes are private user records. They are not Evidence, Predictions,
Decisions, or LLM inputs.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, Field

from atlas.api.deps import get_current_principal, get_notes_service
from atlas.api.errors import ApiError
from atlas.application.notes_service import NotesService
from atlas.modules.identity.domain import AuthenticatedPrincipal
from atlas.modules.instruments.domain.errors import (
    InstrumentNotFoundError,
    UnsupportedInstrumentError,
)
from atlas.modules.notes.domain.errors import (
    EmptyNoteBodyError,
    NoteBodyTooLongError,
    NoteNotFoundError,
)
from atlas.modules.notes.domain.models import MAX_NOTE_BODY_LENGTH, NoteView

router = APIRouter(tags=["notes"])


class NoteBodyRequest(BaseModel):
    """Create/update note body. Identity comes from the session only."""

    model_config = {"extra": "forbid"}

    body: str = Field(..., min_length=1, max_length=MAX_NOTE_BODY_LENGTH)


class NoteResponse(BaseModel):
    id: UUID
    instrument_id: UUID
    symbol: str
    body: str
    created_at: str
    updated_at: str


class NotesListResponse(BaseModel):
    items: list[NoteResponse]


def _note_response(view: NoteView) -> NoteResponse:
    return NoteResponse(
        id=view.id,
        instrument_id=view.instrument_id,
        symbol=view.symbol,
        body=view.body,
        created_at=view.created_at.isoformat(),
        updated_at=view.updated_at.isoformat(),
    )


def _map_notes_error(exc: Exception) -> None:
    if isinstance(exc, InstrumentNotFoundError):
        raise ApiError(
            404,
            "NOT_IN_UNIVERSE",
            "Instrument not found in the supported universe.",
        ) from exc
    if isinstance(exc, UnsupportedInstrumentError):
        raise ApiError(
            404,
            "UNSUPPORTED_INSTRUMENT",
            "Instrument class is not supported in v0.1.",
            details={"instrument_type": exc.instrument_type},
        ) from exc
    if isinstance(exc, NoteNotFoundError):
        raise ApiError(
            404,
            "NOTE_NOT_FOUND",
            "Note not found.",
        ) from exc
    if isinstance(exc, EmptyNoteBodyError):
        raise ApiError(
            400,
            "EMPTY_NOTE_BODY",
            "Note body must not be empty.",
        ) from exc
    if isinstance(exc, NoteBodyTooLongError):
        raise ApiError(
            400,
            "NOTE_BODY_TOO_LONG",
            "Note body exceeds the maximum allowed length.",
            details={"length": exc.length, "maximum": exc.maximum},
        ) from exc
    raise exc


@router.get(
    "/api/v1/instruments/{id_or_symbol}/notes",
    response_model=NotesListResponse,
)
def list_instrument_notes(
    id_or_symbol: str,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    notes: Annotated[NotesService, Depends(get_notes_service)],
) -> NotesListResponse:
    """List the authenticated user's private notes for an instrument (FR-26)."""
    try:
        views = notes.list_for_instrument(principal.user_id, id_or_symbol)
    except (
        InstrumentNotFoundError,
        UnsupportedInstrumentError,
    ) as exc:
        _map_notes_error(exc)
        raise  # pragma: no cover
    return NotesListResponse(items=[_note_response(v) for v in views])


@router.post(
    "/api/v1/instruments/{id_or_symbol}/notes",
    response_model=NoteResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_instrument_note(
    id_or_symbol: str,
    body: NoteBodyRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    notes: Annotated[NotesService, Depends(get_notes_service)],
) -> NoteResponse:
    """Create a private note on a supported instrument."""
    try:
        view = notes.create(principal.user_id, id_or_symbol, body.body)
    except (
        InstrumentNotFoundError,
        UnsupportedInstrumentError,
        EmptyNoteBodyError,
        NoteBodyTooLongError,
    ) as exc:
        _map_notes_error(exc)
        raise  # pragma: no cover
    return _note_response(view)


@router.get(
    "/api/v1/notes/{note_id}",
    response_model=NoteResponse,
)
def get_note(
    note_id: UUID,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    notes: Annotated[NotesService, Depends(get_notes_service)],
) -> NoteResponse:
    """Retrieve one owned note. Cross-user access returns NOTE_NOT_FOUND."""
    try:
        view = notes.get(principal.user_id, note_id)
    except (
        NoteNotFoundError,
        InstrumentNotFoundError,
        UnsupportedInstrumentError,
    ) as exc:
        _map_notes_error(exc)
        raise  # pragma: no cover
    return _note_response(view)


@router.patch(
    "/api/v1/notes/{note_id}",
    response_model=NoteResponse,
)
def update_note(
    note_id: UUID,
    body: NoteBodyRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    notes: Annotated[NotesService, Depends(get_notes_service)],
) -> NoteResponse:
    """Update note body for the authenticated owner only."""
    try:
        view = notes.update(principal.user_id, note_id, body.body)
    except (
        NoteNotFoundError,
        EmptyNoteBodyError,
        NoteBodyTooLongError,
        InstrumentNotFoundError,
        UnsupportedInstrumentError,
    ) as exc:
        _map_notes_error(exc)
        raise  # pragma: no cover
    return _note_response(view)


@router.delete(
    "/api/v1/notes/{note_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_note(
    note_id: UUID,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    notes: Annotated[NotesService, Depends(get_notes_service)],
) -> Response:
    """Hard-delete an owned note. Cross-user access returns NOTE_NOT_FOUND."""
    try:
        notes.delete(principal.user_id, note_id)
    except NoteNotFoundError as exc:
        _map_notes_error(exc)
        raise  # pragma: no cover
    return Response(status_code=status.HTTP_204_NO_CONTENT)
