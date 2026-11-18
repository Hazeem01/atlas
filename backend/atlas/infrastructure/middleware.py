"""HTTP middleware (request ids, future auth/rate-limit hooks)."""

from __future__ import annotations

import logging
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

REQUEST_ID_HEADER = "X-Request-ID"

logger = logging.getLogger("atlas.request")


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Attach a request id to every request/response for structured logs."""

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        incoming = request.headers.get(REQUEST_ID_HEADER)
        request_id = incoming.strip() if incoming else str(uuid.uuid4())
        request.state.request_id = request_id

        adapter = logging.LoggerAdapter(logger, extra={"request_id": request_id})
        adapter.info("%s %s", request.method, request.url.path)

        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = request_id
        return response
