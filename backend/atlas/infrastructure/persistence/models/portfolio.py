"""portfolio.portfolios and portfolio.holdings (Tech Spec §6.3 / §8).

Weights and P&L are not stored; they are derived by the calculation kernel.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    Date,
    ForeignKey,
    Numeric,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from atlas.infrastructure.persistence.base import Base
from atlas.infrastructure.persistence.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from atlas.shared.currency import USD

if TYPE_CHECKING:
    from atlas.infrastructure.persistence.models.identity import User
    from atlas.infrastructure.persistence.models.instruments import Instrument


class Portfolio(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Exactly one long-only USD book per user (POD-3)."""

    __tablename__ = "portfolios"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_portfolios_user_id"),
        CheckConstraint("base_currency = 'USD'", name="base_currency_usd"),
        {"schema": "portfolio"},
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("identity.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    base_currency: Mapped[str] = mapped_column(
        CHAR(3),
        nullable=False,
        default=USD,
        server_default=text("'USD'"),
    )

    user: Mapped[User] = relationship("User", back_populates="portfolio")
    holdings: Mapped[list[Holding]] = relationship(
        "Holding",
        back_populates="portfolio",
        cascade="all, delete-orphan",
    )


class Holding(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Long-only position. quantity > 0; optional average cost and acquired date."""

    __tablename__ = "holdings"
    __table_args__ = (
        UniqueConstraint(
            "portfolio_id",
            "instrument_id",
            name="uq_holdings_portfolio_id_instrument_id",
        ),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        {"schema": "portfolio"},
    )

    portfolio_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("portfolio.portfolios.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("instruments.instruments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    average_cost: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    acquired_on: Mapped[date | None] = mapped_column(Date, nullable=True)

    portfolio: Mapped[Portfolio] = relationship("Portfolio", back_populates="holdings")
    instrument: Mapped[Instrument] = relationship("Instrument")
