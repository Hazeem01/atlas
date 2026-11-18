"""Unit tests for the NFR-13 Evidence source-timestamp invariant (D-05)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from atlas.modules.evidence.domain.errors import EvidenceTemporalError
from atlas.modules.evidence.domain.temporal import (
    EVIDENCE_TEMPORAL_REASONS,
    REASON_CAPTURE_MALFORMED,
    REASON_CAPTURE_MISSING,
    REASON_CAPTURE_NAIVE,
    REASON_PUBLISHED_AFTER_CAPTURE,
    REASON_PUBLISHED_MALFORMED,
    REASON_PUBLISHED_NAIVE,
    validate_source_timestamps,
)

CAPTURED = datetime(2026, 8, 28, 12, 0, tzinfo=UTC)


def _reason(exc_info: pytest.ExceptionInfo[EvidenceTemporalError]) -> str:
    reason = exc_info.value.reason
    assert reason in EVIDENCE_TEMPORAL_REASONS
    return reason


def test_published_before_capture_is_accepted() -> None:
    published = CAPTURED - timedelta(days=3)
    assessment = validate_source_timestamps(
        source_published_at=published,
        captured_at=CAPTURED,
    )
    assert assessment.source_published_at == published
    assert assessment.captured_at == CAPTURED
    assert assessment.provenance_complete is True


def test_equal_timestamps_are_accepted() -> None:
    """A source published at the exact capture instant is not look-ahead."""
    assessment = validate_source_timestamps(
        source_published_at=CAPTURED,
        captured_at=CAPTURED,
    )
    assert assessment.provenance_complete is True


def test_missing_publication_timestamp_is_permitted_but_incomplete() -> None:
    assessment = validate_source_timestamps(
        source_published_at=None,
        captured_at=CAPTURED,
    )
    # The gap must stay visible: captured_at is never substituted.
    assert assessment.source_published_at is None
    assert assessment.provenance_complete is False


def test_published_after_capture_is_rejected() -> None:
    with pytest.raises(EvidenceTemporalError) as exc_info:
        validate_source_timestamps(
            source_published_at=CAPTURED + timedelta(seconds=1),
            captured_at=CAPTURED,
        )
    assert _reason(exc_info) == REASON_PUBLISHED_AFTER_CAPTURE


@pytest.mark.parametrize(
    "malformed",
    [
        "2026-08-01T16:00:00Z",
        date(2026, 8, 1),
        1754060400,
        object(),
    ],
)
def test_malformed_publication_timestamp_is_rejected(malformed: object) -> None:
    with pytest.raises(EvidenceTemporalError) as exc_info:
        validate_source_timestamps(
            source_published_at=malformed,
            captured_at=CAPTURED,
        )
    assert _reason(exc_info) == REASON_PUBLISHED_MALFORMED


def test_naive_publication_timestamp_is_rejected_not_assumed_utc() -> None:
    """A naive stamp that would *pass* if assumed UTC is still rejected."""
    with pytest.raises(EvidenceTemporalError) as exc_info:
        validate_source_timestamps(
            source_published_at=datetime(2026, 8, 1, 16, 0),
            captured_at=CAPTURED,
        )
    assert _reason(exc_info) == REASON_PUBLISHED_NAIVE


def test_timezone_difference_is_compared_in_utc_not_wall_clock() -> None:
    """Wall-clock digits invert the ordering; the UTC instants do not."""
    captured = datetime(2026, 8, 28, 10, 0, tzinfo=timezone(timedelta(hours=1)))
    published = datetime(2026, 8, 28, 5, 0, tzinfo=timezone(-timedelta(hours=4)))
    # published == 09:00Z, captured == 09:00Z — equal instants, accepted.
    assert published.astimezone(UTC) == captured.astimezone(UTC)
    assessment = validate_source_timestamps(
        source_published_at=published,
        captured_at=captured,
    )
    assert assessment.provenance_complete is True


def test_timezone_difference_that_is_genuine_lookahead_is_rejected() -> None:
    captured = datetime(2026, 8, 28, 10, 0, tzinfo=timezone(timedelta(hours=1)))
    published = datetime(2026, 8, 28, 10, 0, tzinfo=timezone(-timedelta(hours=4)))
    # published == 14:00Z, captured == 09:00Z — five hours of look-ahead.
    with pytest.raises(EvidenceTemporalError) as exc_info:
        validate_source_timestamps(
            source_published_at=published,
            captured_at=captured,
        )
    assert _reason(exc_info) == REASON_PUBLISHED_AFTER_CAPTURE


def test_missing_capture_timestamp_is_rejected() -> None:
    with pytest.raises(EvidenceTemporalError) as exc_info:
        validate_source_timestamps(source_published_at=CAPTURED, captured_at=None)
    assert _reason(exc_info) == REASON_CAPTURE_MISSING


def test_malformed_capture_timestamp_is_rejected() -> None:
    with pytest.raises(EvidenceTemporalError) as exc_info:
        validate_source_timestamps(source_published_at=None, captured_at="now")
    assert _reason(exc_info) == REASON_CAPTURE_MALFORMED


def test_naive_capture_timestamp_is_rejected() -> None:
    with pytest.raises(EvidenceTemporalError) as exc_info:
        validate_source_timestamps(
            source_published_at=None,
            captured_at=datetime(2026, 8, 28, 12, 0),
        )
    assert _reason(exc_info) == REASON_CAPTURE_NAIVE


def test_error_message_carries_no_provider_payload() -> None:
    """Reason codes are safe to persist and surface (no source text/paths)."""
    with pytest.raises(EvidenceTemporalError) as exc_info:
        validate_source_timestamps(
            source_published_at="secret-corpus-path/filing.htm",
            captured_at=CAPTURED,
        )
    assert "secret-corpus-path" not in str(exc_info.value)
