"""Shared API rate-limit helpers (Stage 11)."""

from __future__ import annotations

from uuid import UUID

from atlas.api.errors import ApiError
from atlas.config import Settings
from atlas.infrastructure.identity.rate_limit import api_rate_limiter


def enforce_user_rate_limit(
    *,
    settings: Settings,
    action: str,
    user_id: UUID,
    limit: int,
    window_seconds: int,
) -> None:
    """Reject with 429 when the per-user action budget is exhausted."""
    key = f"{action}:{user_id}"
    allowed = api_rate_limiter.allow(
        key,
        limit=limit,
        window_seconds=window_seconds,
    )
    if not allowed:
        raise ApiError(429, "RATE_LIMITED", "Too many requests. Try again later.")
