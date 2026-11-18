"""Notes application/domain errors (typed, ownership-aware)."""

from __future__ import annotations

from uuid import UUID


class NoteNotFoundError(Exception):
    """No note for this user + note_id (maps to 404; hides cross-user existence)."""

    def __init__(self, note_id: UUID) -> None:
        self.note_id = note_id
        super().__init__(f"Note not found: {note_id}")


class EmptyNoteBodyError(ValueError):
    """Note body is empty or whitespace-only after trim."""

    def __init__(self) -> None:
        super().__init__("Note body must not be empty.")


class NoteBodyTooLongError(ValueError):
    """Note body exceeds the application maximum length."""

    def __init__(self, length: int, maximum: int) -> None:
        self.length = length
        self.maximum = maximum
        super().__init__(f"Note body length {length} exceeds maximum {maximum}.")
