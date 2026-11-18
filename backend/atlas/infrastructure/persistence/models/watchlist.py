"""watchlist.watchlist_items (Tech Spec §6.3 / §11).

One logical watchlist per user, keyed by user_id. No prices owned here.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from atlas.infrastructure.persistence.base import Base
from atlas.infrastructure.persistence.mixins import CreatedAtMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from atlas.infrastructure.persistence.models.identity import User
    from atlas.infrastructure.persistence.models.instruments import Instrument


class WatchlistItem(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Per-user watchlist membership."""

    __tablename__ = "watchlist_items"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "instrument_id",
            name="uq_watchlist_items_user_id_instrument_id",
        ),
        {"schema": "watchlist"},
    )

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

    user: Mapped[User] = relationship("User", back_populates="watchlist_items")
    instrument: Mapped[Instrument] = relationship("Instrument")
