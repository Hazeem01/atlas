"""notes.notes (Tech Spec §6.3 / §12).

Private per-user notes. Hard-deleted. Never auto-converted into Decisions.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from atlas.infrastructure.persistence.base import Base
from atlas.infrastructure.persistence.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from atlas.infrastructure.persistence.models.identity import User
    from atlas.infrastructure.persistence.models.instruments import Instrument


class Note(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Private ticker note owned by a single user."""

    __tablename__ = "notes"
    __table_args__ = {"schema": "notes"}

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("identity.users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("instruments.instruments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)

    user: Mapped[User] = relationship("User", back_populates="notes")
    instrument: Mapped[Instrument] = relationship("Instrument")
