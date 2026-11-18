"""Session cookie helpers for browser authentication.

httpOnly cookies carry the raw session token. The token must never appear in
JSON responses or ordinary application logs.
"""

from __future__ import annotations

from typing import Literal

from fastapi import Response

from atlas.config import Settings

# SameSite=Lax: sent on same-site requests; blocks most cross-site CSRF POSTs.
COOKIE_SAMESITE: Literal["lax"] = "lax"


def set_session_cookie(response: Response, settings: Settings, raw_token: str) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=COOKIE_SAMESITE,
        max_age=settings.session_ttl_seconds,
        path="/",
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        samesite=COOKIE_SAMESITE,
    )
