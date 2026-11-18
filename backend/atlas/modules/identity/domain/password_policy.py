"""Password policy for the D9 deferred email/password fallback.

Policy is intentionally minimal for private beta. D9 may replace passwords
entirely (magic link / hosted IdP); keep this replaceable behind AuthProvider.
"""

from __future__ import annotations

from atlas.modules.identity.domain.errors import ValidationFailedError

DEFAULT_PASSWORD_MIN_LENGTH = 8
DEFAULT_PASSWORD_MAX_LENGTH = 128


def validate_password(
    password: str,
    *,
    min_length: int = DEFAULT_PASSWORD_MIN_LENGTH,
    max_length: int = DEFAULT_PASSWORD_MAX_LENGTH,
) -> str:
    """Return the password if valid; raise ValidationFailedError otherwise.

    Messages must not echo the submitted password.
    """
    if not isinstance(password, str):
        raise ValidationFailedError("Password is required.")
    if len(password) < min_length:
        raise ValidationFailedError(f"Password must be at least {min_length} characters.")
    if len(password) > max_length:
        raise ValidationFailedError(f"Password must be at most {max_length} characters.")
    if password.strip() == "":
        raise ValidationFailedError("Password must not be blank.")
    return password
