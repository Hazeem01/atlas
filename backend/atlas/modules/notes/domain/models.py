"""Notes read models. Ownership is keyed by authenticated user_id.

Notes are private user-authored records. They are never Evidence,
Predictions, Decisions, or LLM inputs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

# Conservative application limit (Tech Spec §22 requires length limits;
# PRD/Tech Spec do not define a numeric max). Documented in STAGE-9-NOTES.md.
MAX_NOTE_BODY_LENGTH = 8_000


@dataclass(frozen=True, slots=True)
class NoteRecord:
    """Persisted private note row."""

    id: UUID
    user_id: UUID
    instrument_id: UUID
    body: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class NoteView:
    """Enriched note for API/UI display (instrument symbol joined at read)."""

    id: UUID
    user_id: UUID
    instrument_id: UUID
    symbol: str
    body: str
    created_at: datetime
    updated_at: datetime
