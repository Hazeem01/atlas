"""Authenticated principal — the only identity trusted by application code."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    """Server-verified identity derived from a session (never from client input)."""

    user_id: UUID
    email: str
