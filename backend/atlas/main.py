"""FastAPI application factory.

Wires configuration, middleware, and routers.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from atlas.api import (
    auth_router,
    evidence_router,
    health_router,
    instruments_router,
    market_data_router,
    notes_router,
    portfolio_router,
    research_router,
    watchlist_router,
)
from atlas.api.csrf import CookieCsrfMiddleware
from atlas.api.errors import register_exception_handlers
from atlas.config import get_settings
from atlas.infrastructure.logging import configure_logging
from atlas.infrastructure.middleware import RequestIdMiddleware
from atlas.infrastructure.request_limits import RequestSizeLimitMiddleware
from atlas.infrastructure.security_headers import SecurityHeadersMiddleware


def create_app() -> FastAPI:
    """Create the Atlas API application."""
    settings = get_settings()
    configure_logging(settings.log_level)

    # OpenAPI UI is local/test only — production must not expose the surface.
    docs_url = "/docs" if settings.is_local_or_test else None
    redoc_url = "/redoc" if settings.is_local_or_test else None
    openapi_url = "/openapi.json" if settings.is_local_or_test else None

    application = FastAPI(
        title="Atlas",
        version="0.1.0",
        description=(
            "Atlas market intelligence API. "
            "v0.1 is a research and portfolio foundation — not advice, "
            "and it does not emit recommendations or predictions."
        ),
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
    )

    register_exception_handlers(application)

    # Middleware order: last added runs first on the request.
    application.add_middleware(CookieCsrfMiddleware)
    application.add_middleware(RequestSizeLimitMiddleware)
    application.add_middleware(SecurityHeadersMiddleware)
    application.add_middleware(RequestIdMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.web_origin],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Accept",
            "Content-Type",
            "X-Request-ID",
            "Origin",
            "Referer",
        ],
        expose_headers=["X-Request-ID"],
    )

    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(instruments_router)
    application.include_router(market_data_router)
    application.include_router(watchlist_router)
    application.include_router(portfolio_router)
    application.include_router(research_router)
    application.include_router(evidence_router)
    application.include_router(notes_router)

    return application


app = create_app()
