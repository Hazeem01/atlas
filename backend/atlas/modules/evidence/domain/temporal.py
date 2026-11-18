"""Deterministic look-ahead guard for Evidence source timestamps (NFR-13, D-05).

Atlas must never present a sourced claim as if it were available before its
source was actually published. The single invariant enforced here is:

    source_published_at <= captured_at

evaluated in UTC, whenever the source publication timestamp is known.

Design constraints (D-05 / POD D7):

- A publication timestamp is **never invented**. A missing timestamp stays
  missing (``None``); ``captured_at`` is **never** substituted for it.
- Validation is deterministic and lives at the Evidence/research boundary. It
  is not delegated to an LLM prompt and must not be re-implemented per
  provider.
- A timestamp that cannot be compared deterministically (wrong type, or naive
  with no timezone) is **rejected**, not guessed. Assuming a timezone would
  silently move a boundary-case source across the capture instant.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from atlas.modules.evidence.domain.errors import EvidenceTemporalError

REASON_CAPTURE_MISSING = "capture_timestamp_missing"
REASON_CAPTURE_MALFORMED = "capture_timestamp_malformed"
REASON_CAPTURE_NAIVE = "capture_timestamp_not_timezone_aware"
REASON_PUBLISHED_MALFORMED = "source_published_at_malformed"
REASON_PUBLISHED_NAIVE = "source_published_at_not_timezone_aware"
REASON_PUBLISHED_AFTER_CAPTURE = "source_published_after_capture"

#: Every reason code this module can raise. Exposed so callers (and tests) can
#: assert on the closed set instead of on free-text messages.
EVIDENCE_TEMPORAL_REASONS = frozenset(
    {
        REASON_CAPTURE_MISSING,
        REASON_CAPTURE_MALFORMED,
        REASON_CAPTURE_NAIVE,
        REASON_PUBLISHED_MALFORMED,
        REASON_PUBLISHED_NAIVE,
        REASON_PUBLISHED_AFTER_CAPTURE,
    }
)


@dataclass(frozen=True, slots=True)
class SourceTimestampAssessment:
    """Outcome of a successful check. Timestamps are returned verbatim.

    ``provenance_complete`` is ``False`` when the source publication timestamp
    is unknown. That is a permitted but *incomplete* provenance state: the
    Evidence is persisted with ``source_published_at = NULL`` so the gap stays
    visible rather than being papered over with the capture time.
    """

    source_published_at: datetime | None
    captured_at: datetime
    provenance_complete: bool


def _is_datetime(value: object) -> bool:
    # ``date`` is not accepted: a date alone cannot be ordered against an
    # instant without inventing a time of day.
    return isinstance(value, datetime)


def validate_source_timestamps(
    *,
    source_published_at: object,
    captured_at: object,
) -> SourceTimestampAssessment:
    """Enforce ``source_published_at <= captured_at``.

    Raises:
        EvidenceTemporalError: with a stable ``reason`` code and no provider
            payload text, so the reason can be persisted and surfaced safely.
    """
    if captured_at is None:
        raise EvidenceTemporalError(REASON_CAPTURE_MISSING)
    if not _is_datetime(captured_at):
        raise EvidenceTemporalError(REASON_CAPTURE_MALFORMED)
    assert isinstance(captured_at, datetime)  # narrowed by _is_datetime
    if captured_at.tzinfo is None or captured_at.utcoffset() is None:
        raise EvidenceTemporalError(REASON_CAPTURE_NAIVE)

    if source_published_at is None:
        return SourceTimestampAssessment(
            source_published_at=None,
            captured_at=captured_at,
            provenance_complete=False,
        )

    if not _is_datetime(source_published_at):
        raise EvidenceTemporalError(REASON_PUBLISHED_MALFORMED)
    assert isinstance(source_published_at, datetime)  # narrowed by _is_datetime
    if source_published_at.tzinfo is None or source_published_at.utcoffset() is None:
        raise EvidenceTemporalError(REASON_PUBLISHED_NAIVE)

    # Compare in UTC so a source published at 09:00-04:00 is not judged against
    # a capture stamped 10:00+01:00 by wall-clock digits.
    if source_published_at.astimezone(UTC) > captured_at.astimezone(UTC):
        raise EvidenceTemporalError(REASON_PUBLISHED_AFTER_CAPTURE)

    return SourceTimestampAssessment(
        source_published_at=source_published_at,
        captured_at=captured_at,
        provenance_complete=True,
    )
