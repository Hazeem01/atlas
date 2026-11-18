"""Job queue retry / lease policy (deterministic; no jitter)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from atlas.config.settings import Settings


@dataclass(frozen=True, slots=True)
class JobQueuePolicy:
    """Bounded retry and RUNNING-lease thresholds for the Postgres queue."""

    max_attempts: int = 3
    backoff_base_seconds: float = 2.0
    backoff_max_seconds: float = 60.0
    running_lease_seconds: float = 300.0

    @classmethod
    def from_settings(cls, settings: Settings) -> JobQueuePolicy:
        return cls(
            max_attempts=settings.job_max_attempts,
            backoff_base_seconds=settings.job_retry_backoff_base_seconds,
            backoff_max_seconds=settings.job_retry_backoff_max_seconds,
            running_lease_seconds=settings.job_running_lease_seconds,
        )


def compute_retry_delay_seconds(
    attempts: int,
    *,
    base_seconds: float,
    max_seconds: float,
) -> float:
    """Deterministic exponential backoff after a failed attempt.

    ``attempts`` is the claim count already recorded on the job (incremented at
    claim time). Delay is ``min(max, base * 2**(attempts-1))``.
    """
    if attempts < 1:
        attempts = 1
    if base_seconds <= 0:
        return 0.0
    delay = base_seconds * (2 ** (attempts - 1))
    return float(min(max_seconds, delay))


def compute_retry_available_at(
    attempts: int,
    *,
    now: datetime,
    base_seconds: float,
    max_seconds: float,
) -> datetime:
    delay = compute_retry_delay_seconds(
        attempts,
        base_seconds=base_seconds,
        max_seconds=max_seconds,
    )
    return now + timedelta(seconds=delay)
