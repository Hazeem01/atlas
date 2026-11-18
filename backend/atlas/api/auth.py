"""Authentication HTTP routes (Tech Spec §14.2 /auth).

D9 deferred fallback: email/password + httpOnly session cookie.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, Field

from atlas.api.cookies import clear_session_cookie, set_session_cookie
from atlas.api.deps import get_auth_service, get_current_principal, raw_session_token
from atlas.api.errors import ApiError
from atlas.application.auth_service import AuthService
from atlas.config import Settings, get_settings
from atlas.infrastructure.identity.rate_limit import auth_rate_limiter
from atlas.modules.identity.domain import (
    AuthenticatedPrincipal,
    EmailTakenError,
    InvalidCredentialsError,
    ValidationFailedError,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    model_config = {"extra": "forbid"}

    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class LoginRequest(BaseModel):
    model_config = {"extra": "forbid"}

    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class UserResponse(BaseModel):
    id: UUID
    email: str


class AuthUserEnvelope(BaseModel):
    user: UserResponse


def _client_ip(request: Request, settings: Settings) -> str:
    """Resolve client IP for rate limiting.

    X-Forwarded-For is only honoured when TRUST_PROXY_HEADERS is enabled
    (deployment behind a trusted reverse proxy that overwrites the header).
    Otherwise clients could rotate spoofed XFF values to bypass auth limits.
    """
    if settings.trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip() or "unknown"
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _enforce_auth_rate_limit(request: Request, settings: Settings, action: str) -> None:
    key = f"{action}:{_client_ip(request, settings)}"
    allowed = auth_rate_limiter.allow(
        key,
        limit=settings.auth_rate_limit_attempts,
        window_seconds=settings.auth_rate_limit_window_seconds,
    )
    if not allowed:
        raise ApiError(429, "RATE_LIMITED", "Too many attempts. Try again later.")


def _user_envelope(principal: AuthenticatedPrincipal) -> AuthUserEnvelope:
    return AuthUserEnvelope(user=UserResponse(id=principal.user_id, email=principal.email))


@router.post(
    "/register",
    response_model=AuthUserEnvelope,
    status_code=status.HTTP_201_CREATED,
)
def register(
    body: RegisterRequest,
    request: Request,
    response: Response,
    auth: Annotated[AuthService, Depends(get_auth_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthUserEnvelope:
    """Create an account and establish a server-side session (Set-Cookie)."""
    _enforce_auth_rate_limit(request, settings, "register")
    try:
        result = auth.register(body.email, body.password)
    except EmailTakenError as exc:
        raise ApiError(409, "EMAIL_TAKEN", "An account with this email already exists.") from exc
    except ValidationFailedError as exc:
        raise ApiError(400, "VALIDATION", exc.message) from exc

    set_session_cookie(response, settings, result.raw_token)
    return _user_envelope(result.principal)


@router.post("/login", response_model=AuthUserEnvelope)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    auth: Annotated[AuthService, Depends(get_auth_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthUserEnvelope:
    """Authenticate and establish a server-side session (Set-Cookie)."""
    _enforce_auth_rate_limit(request, settings, "login")
    try:
        result = auth.login(body.email, body.password)
    except InvalidCredentialsError as exc:
        raise ApiError(401, "INVALID_CREDENTIALS", "Invalid email or password.") from exc
    except ValidationFailedError as exc:
        # Login should not leak validation detail that distinguishes accounts.
        raise ApiError(401, "INVALID_CREDENTIALS", "Invalid email or password.") from exc

    set_session_cookie(response, settings, result.raw_token)
    return _user_envelope(result.principal)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    auth: Annotated[AuthService, Depends(get_auth_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    """Revoke the current session and clear the browser cookie."""
    token = raw_session_token(request, settings)
    auth.logout(token)
    clear_session_cookie(response, settings)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=AuthUserEnvelope)
def me(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
) -> AuthUserEnvelope:
    """Return the authenticated user's safe identity (never hashes or tokens).

    Identity is taken solely from the verified session cookie — request
    parameters cannot substitute another user.
    """
    return _user_envelope(principal)
