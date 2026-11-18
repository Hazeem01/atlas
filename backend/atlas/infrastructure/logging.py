"""Structured logging helpers.

Never log secrets, password hashes, cost basis, or note bodies by default
(Tech Spec §20). Stage 11 adds a redaction filter for accidental secret leakage.
"""

from __future__ import annotations

import logging
import re
import sys
from typing import Any

# Patterns that must never appear in log output (case-insensitive).
_REDACT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)(password[\"']?\s*[:=]\s*[\"']?)([^\"'\s,}&]+)"),
    re.compile(r"(?i)(atlas_session=)([^;\s]+)"),
    re.compile(r"(?i)(cookie[\"']?\s*[:=]\s*[\"']?)([^\"'\s,}&]+)"),
    re.compile(r"(?i)(authorization[\"']?\s*[:=]\s*[\"']?)([^\"'\s,}&]+)"),
    re.compile(r"(?i)(session_secret[\"']?\s*[:=]\s*[\"']?)([^\"'\s,}&]+)"),
    re.compile(r"(?i)(api[_-]?key[\"']?\s*[:=]\s*[\"']?)([^\"'\s,}&]+)"),
    re.compile(r"(?i)(llm_api_key[\"']?\s*[:=]\s*[\"']?)([^\"'\s,}&]+)"),
    re.compile(r"\$argon2[^\s\"']+"),
)


class RedactingFilter(logging.Filter):
    """Scrub sensitive tokens from log records before emission."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 — never break logging
            return True
        redacted = message
        for pattern in _REDACT_PATTERNS:
            if pattern.groups:
                redacted = pattern.sub(r"\1[REDACTED]", redacted)
            else:
                redacted = pattern.sub("[REDACTED]", redacted)
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


def configure_logging(level: str = "INFO") -> None:
    """Configure root logging for the API process."""
    root = logging.getLogger()
    if root.handlers:
        root.setLevel(level)
        _ensure_redaction(root)
        return

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s %(levelname)s [%(name)s] request_id=%(request_id)s %(message)s",
            defaults={"request_id": "-"},
        )
    )
    handler.addFilter(RedactingFilter())
    root.addHandler(handler)
    root.setLevel(level)
    root.addFilter(RedactingFilter())


def _ensure_redaction(root: logging.Logger) -> None:
    has_filter = any(isinstance(f, RedactingFilter) for f in root.filters)
    if not has_filter:
        root.addFilter(RedactingFilter())
    for handler in root.handlers:
        if not any(isinstance(f, RedactingFilter) for f in handler.filters):
            handler.addFilter(RedactingFilter())


def bind_request_id(logger: logging.Logger, request_id: str) -> logging.LoggerAdapter[Any]:
    """Return a logger adapter that always includes request_id."""
    return logging.LoggerAdapter(logger, extra={"request_id": request_id})
