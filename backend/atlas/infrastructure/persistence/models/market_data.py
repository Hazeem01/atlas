"""market_data.market_quotes and market_data.market_price_history (Tech Spec §6.3).

Quotes are append-friendly; latest quote is a query, not an overwrite.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    Uuid,
    desc,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from atlas.infrastructure.persistence.base import Base
from atlas.infrastructure.persistence.mixins import CreatedAtMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from atlas.infrastructure.persistence.models.instruments import Instrument


class MarketQuote(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """As-of quote. as_of is when the price was true; observed_at is when Atlas learned it."""

    __tablename__ = "market_quotes"
    __table_args__ = (
        CheckConstraint("currency = 'USD'", name="currency_usd"),
        Index("ix_market_quotes_instrument_id_as_of", "instrument_id", desc("as_of")),
        {"schema": "market_data"},
    )

    instrument_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("instruments.instruments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    is_delayed: Mapped[bool] = mapped_column(Boolean, nullable=False)

    instrument: Mapped[Instrument] = relationship("Instrument")


class MarketPriceHistory(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Session bar. adjustment_policy must be labelled in the UI when displayed."""

    __tablename__ = "market_price_history"
    __table_args__ = (
        UniqueConstraint(
            "instrument_id",
            "session_date",
            "adjustment_policy",
            "source",
            name="uq_market_price_history_instrument_session_policy_source",
        ),
        Index(
            "ix_market_price_history_instrument_id_session_date",
            "instrument_id",
            "session_date",
        ),
        {"schema": "market_data"},
    )

    instrument_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("instruments.instruments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    session_date: Mapped[date] = mapped_column(Date, nullable=False)
    open: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    high: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    low: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    close: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    volume: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    adjustment_policy: Mapped[str] = mapped_column(Text, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)

    instrument: Mapped[Instrument] = relationship("Instrument")
