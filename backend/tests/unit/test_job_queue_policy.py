"""Unit tests for deterministic job retry backoff (queue hardening)."""

from __future__ import annotations

from datetime import UTC, datetime

from atlas.modules.jobs.policy import (
    JobQueuePolicy,
    compute_retry_available_at,
    compute_retry_delay_seconds,
)


def test_exponential_backoff_schedule() -> None:
    assert compute_retry_delay_seconds(1, base_seconds=2.0, max_seconds=60.0) == 2.0
    assert compute_retry_delay_seconds(2, base_seconds=2.0, max_seconds=60.0) == 4.0
    assert compute_retry_delay_seconds(3, base_seconds=2.0, max_seconds=60.0) == 8.0
    assert compute_retry_delay_seconds(4, base_seconds=2.0, max_seconds=60.0) == 16.0


def test_backoff_capped_at_maximum() -> None:
    assert compute_retry_delay_seconds(10, base_seconds=2.0, max_seconds=60.0) == 60.0
    assert compute_retry_delay_seconds(3, base_seconds=30.0, max_seconds=60.0) == 60.0


def test_zero_base_means_immediate_retry() -> None:
    assert compute_retry_delay_seconds(1, base_seconds=0.0, max_seconds=60.0) == 0.0
    assert compute_retry_delay_seconds(5, base_seconds=0.0, max_seconds=60.0) == 0.0


def test_available_at_is_deterministic() -> None:
    now = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
    first = compute_retry_available_at(1, now=now, base_seconds=2.0, max_seconds=60.0)
    second = compute_retry_available_at(1, now=now, base_seconds=2.0, max_seconds=60.0)
    assert first == second
    assert (first - now).total_seconds() == 2.0


def test_policy_defaults_are_safe_local_values() -> None:
    policy = JobQueuePolicy()
    assert policy.max_attempts == 3
    assert policy.backoff_base_seconds == 2.0
    assert policy.backoff_max_seconds == 60.0
    assert policy.running_lease_seconds == 300.0
