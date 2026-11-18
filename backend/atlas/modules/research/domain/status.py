"""Research artifact status vocabulary (Tech Spec §6.3 / §10)."""

from typing import Final

ARTIFACT_STATUS_PENDING: Final = "PENDING"
ARTIFACT_STATUS_READY: Final = "READY"
ARTIFACT_STATUS_REJECTED: Final = "REJECTED"
ARTIFACT_STATUS_FAILED: Final = "FAILED"

ARTIFACT_STATUSES: Final[frozenset[str]] = frozenset(
    {
        ARTIFACT_STATUS_PENDING,
        ARTIFACT_STATUS_READY,
        ARTIFACT_STATUS_REJECTED,
        ARTIFACT_STATUS_FAILED,
    }
)
