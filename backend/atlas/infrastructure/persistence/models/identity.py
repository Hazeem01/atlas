"""identity.users and identity.sessions (Tech Spec §6.3).

Session table supports the D9 deferred fallback (first-party sessions).
HTTP auth routes live in atlas.api.auth (Stage 3).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Text, Uuid, text
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from atlas.infrastructure.persistence.base import Base
from atlas.infrastructure.persistence.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from atlas.shared.time import utc_now

if TYPE_CHECKING:
    from atlas.infrastructure.persistence.models.notes import Note
    from atlas.infrastructure.persistence.models.portfolio import Portfolio
    from atlas.infrastructure.persistence.models.research import ResearchArtifact
    from atlas.infrastructure.persistence.models.watchlist import WatchlistItem


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Authenticated Atlas user. Internal identity is always user_id (UUID)."""

    __tablename__ = "users"
    __table_args__ = {"schema": "identity"}

    email: Mapped[str] = mapped_column(CITEXT, unique=True, nullable=False)
    auth_subject: Mapped[str | None] = mapped_column(Text, nullable=True)
    password_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    sessions: Mapped[list[AuthSession]] = relationship(
        "AuthSession",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    portfolio: Mapped[Portfolio | None] = relationship(
        "Portfolio",
        back_populates="user",
        uselist=False,
    )
    watchlist_items: Mapped[list[WatchlistItem]] = relationship(
        "WatchlistItem",
        back_populates="user",
        passive_deletes=True,
    )
    notes: Mapped[list[Note]] = relationship(
        "Note",
        back_populates="user",
        passive_deletes=True,
    )
    research_artifacts: Mapped[list[ResearchArtifact]] = relationship(
        "ResearchArtifact",
        back_populates="user",
    )


class AuthSession(UUIDPrimaryKeyMixin, Base):
    """Server-side session. Store token_hash only — never the raw token."""

    __tablename__ = "sessions"
    __table_args__ = {"schema": "identity"}

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("identity.users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token_hash: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=text("now()"),
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship("User", back_populates="sessions")
