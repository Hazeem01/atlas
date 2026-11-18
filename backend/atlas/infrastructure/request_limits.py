"""Request body size guard (basic resource-exhaustion protection)."""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from atlas.api.errors import error_response
from atlas.config import get_settings


class RequestSizeLimitMiddleware(BaseHTTPMiddleware):
    """Reject requests that declare an oversized Content-Length."""

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        settings = get_settings()
        raw = request.headers.get("content-length")
        if raw is not None:
            try:
                length = int(raw)
            except ValueError:
                return error_response(400, "VALIDATION", "Invalid request.")
            if length < 0 or length > settings.max_request_body_bytes:
                return error_response(
                    413,
                    "PAYLOAD_TOO_LARGE",
                    "Request body is too large.",
                )
        return await call_next(request)
