"""Origin/Referer CSRF checks for cookie-authenticated mutating requests.

Tech Spec §13.3 / §22: CSRF protection for cookie-based mutations.
SameSite=Lax is the primary browser mitigation; Origin/Referer validation is
defence in depth for cross-origin browser clients (Next.js → API).

Stage 11: when a session cookie is present on an unsafe method, Origin or
Referer matching WEB_ORIGIN is required (fail closed). Missing both headers
is still allowed for unauthenticated mutations (e.g. register/login from
non-browser tooling) because there is no cookie to abuse via CSRF.
"""

from __future__ import annotations

from urllib.parse import urlparse

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from atlas.api.errors import error_response
from atlas.config import get_settings

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


def _origin_allowed(origin: str, web_origin: str) -> bool:
    return origin.rstrip("/") == web_origin.rstrip("/")


def _referer_allowed(referer: str, web_origin: str) -> bool:
    try:
        parsed = urlparse(referer)
    except ValueError:
        return False
    if not parsed.scheme or not parsed.netloc:
        return False
    referer_origin = f"{parsed.scheme}://{parsed.netloc}"
    return _origin_allowed(referer_origin, web_origin)


class CookieCsrfMiddleware(BaseHTTPMiddleware):
    """Reject mutating requests with mismatched or missing Origin/Referer.

    Rules:
    - Safe methods always pass.
    - If Origin is present, it must match WEB_ORIGIN.
    - Else if Referer is present, its origin must match WEB_ORIGIN.
    - Else if a session cookie is present, reject (CSRF fail-closed).
    - Else allow (unauthenticated mutation without cookie).
    """

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        if request.method in _SAFE_METHODS:
            return await call_next(request)

        settings = get_settings()
        origin = request.headers.get("origin")
        referer = request.headers.get("referer")
        has_session_cookie = settings.session_cookie_name in request.cookies

        if origin is not None:
            if not _origin_allowed(origin, settings.web_origin):
                return error_response(
                    403,
                    "CSRF_REJECTED",
                    "Request origin is not allowed.",
                )
            return await call_next(request)

        if referer is not None:
            if not _referer_allowed(referer, settings.web_origin):
                return error_response(
                    403,
                    "CSRF_REJECTED",
                    "Request origin is not allowed.",
                )
            return await call_next(request)

        if has_session_cookie:
            return error_response(
                403,
                "CSRF_REJECTED",
                "Request origin is not allowed.",
            )

        return await call_next(request)
