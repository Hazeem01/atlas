"""Identity domain errors (mapped to HTTP at the API boundary)."""

from __future__ import annotations


class IdentityError(Exception):
    """Base class for identity/auth domain failures."""


class EmailTakenError(IdentityError):
    """Email already registered."""


class InvalidCredentialsError(IdentityError):
    """Login failed — do not distinguish unknown account vs bad password."""


class ValidationFailedError(IdentityError):
    """Input failed identity validation (safe message for clients)."""

    def __init__(self, message: str = "Invalid request.") -> None:
        super().__init__(message)
        self.message = message


class UnauthenticatedError(IdentityError):
    """No valid session for the request."""
