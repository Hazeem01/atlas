"""instruments.instruments (Tech Spec §6.3 / §7).

instrument_type is TEXT (open set), not a closed two-value database enum.
v0.1 writes are restricted to EQUITY/ETF in the application/domain layer.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import CHAR, Boolean, CheckConstraint, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from atlas.infrastructure.persistence.base import Base
from atlas.infrastructure.persistence.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from atlas.shared.currency import USD


class Instrument(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Canonical instrument identity. Vendor ids are never the primary key."""

    __tablename__ = "instruments"
    __table_args__ = (
        UniqueConstraint("symbol", name="uq_instruments_symbol"),
        CheckConstraint("currency = 'USD'", name="currency_usd"),
        CheckConstraint("symbol = upper(symbol)", name="symbol_uppercase"),
        {"schema": "instruments"},
    )

    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    instrument_type: Mapped[str] = mapped_column(Text, nullable=False)
    exchange: Mapped[str | None] = mapped_column(Text, nullable=True)
    currency: Mapped[str] = mapped_column(
        CHAR(3),
        nullable=False,
        default=USD,
        server_default=text("'USD'"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    profile_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
