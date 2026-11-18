"""UTC clock helpers.

Timestamps stored by Atlas are UTC. Callers must not persist naive local times.
"""

from datetime import UTC, datetime


def utc_now() -> datetime:
    """Return the current instant as an aware UTC datetime."""
    return datetime.now(UTC)
