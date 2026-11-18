"""Note body invariants — trim, non-empty, max length. No interpretation."""

from __future__ import annotations

from atlas.modules.notes.domain.errors import EmptyNoteBodyError, NoteBodyTooLongError
from atlas.modules.notes.domain.models import MAX_NOTE_BODY_LENGTH


def normalise_note_body(body: str, *, max_length: int = MAX_NOTE_BODY_LENGTH) -> str:
    """Trim surrounding whitespace; reject empty or over-long bodies.

    Does not silently truncate. Does not rewrite, classify, or interpret text.
    """
    normalised = body.strip()
    if not normalised:
        raise EmptyNoteBodyError()
    if len(normalised) > max_length:
        raise NoteBodyTooLongError(len(normalised), max_length)
    return normalised
