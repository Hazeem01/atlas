"""Liveness and readiness endpoints.

Responses must never include DATABASE_URL, credentials, or other secrets.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response, status

from atlas.config import get_settings
from atlas.infrastructure.db import check_database_connectivity

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict[str, str]:
    """Process liveness — does not require database connectivity."""
    return {"status": "ok"}


@router.get("/ready")
def ready(response: Response) -> dict[str, Any]:
    """Readiness — verifies PostgreSQL connectivity without exposing secrets."""
    settings = get_settings()
    database_ok = check_database_connectivity(settings)
    if database_ok:
        return {
            "status": "ok",
            "database": "up",
            "app_env": settings.app_env,
        }

    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {
        "status": "unavailable",
        "database": "down",
        "app_env": settings.app_env,
    }
