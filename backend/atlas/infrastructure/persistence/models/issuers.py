"""instruments.issuers, issuer_identifiers, issuer_instrument_links.

Atlas UUID is the only canonical issuer identity. SEC CIK and other external
identifiers live in issuer_identifiers. Instrument links are explicit and
carry a confirmation state — never inferred from ticker or name.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from atlas.infrastructure.persistence.base import Base
from atlas.infrastructure.persistence.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from atlas.modules.issuers.domain.confirmation import (
    CONFIRMATION_STATE_CONFIRMED,
    CONFIRMATION_STATE_PENDING,
)
from atlas.modules.issuers.domain.identifier_systems import IDENTIFIER_SYSTEM_SEC_CIK
from atlas.shared.time import utc_now

if TYPE_CHECKING:
    from atlas.infrastructure.persistence.models.instruments import Instrument

_CONFIRMATION_VALUES = f"('{CONFIRMATION_STATE_PENDING}', '{CONFIRMATION_STATE_CONFIRMED}')"
_IDENTIFIER_SYSTEM_VALUES = f"('{IDENTIFIER_SYSTEM_SEC_CIK}')"
_BLANK = r"E' \t\n\r'"


class Issuer(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Atlas-owned issuer identity. External ids never replace this UUID."""

    __tablename__ = "issuers"
    __table_args__ = (
        CheckConstraint(
            rf"char_length(btrim(name, {_BLANK})) > 0",
            name="name_not_blank",
        ),
        {"schema": "instruments"},
    )

    name: Mapped[str] = mapped_column(Text, nullable=False)

    identifiers: Mapped[list[IssuerIdentifier]] = relationship(
        "IssuerIdentifier",
        back_populates="issuer",
        cascade="all, delete-orphan",
    )
    instrument_links: Mapped[list[IssuerInstrumentLink]] = relationship(
        "IssuerInstrumentLink",
        back_populates="issuer",
        cascade="all, delete-orphan",
    )


class IssuerIdentifier(UUIDPrimaryKeyMixin, Base):
    """External issuer identifier (source-scoped natural key). Not Atlas identity."""

    __tablename__ = "issuer_identifiers"
    __table_args__ = (
        UniqueConstraint("id_system", "id_value", name="uq_issuer_identifiers_system_value"),
        UniqueConstraint("issuer_id", "id_system", name="uq_issuer_identifiers_issuer_system"),
        CheckConstraint(
            f"id_system IN {_IDENTIFIER_SYSTEM_VALUES}",
            name="id_system_vocabulary",
        ),
        CheckConstraint(
            rf"char_length(btrim(id_value, {_BLANK})) > 0",
            name="id_value_not_blank",
        ),
        {"schema": "instruments"},
    )

    issuer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("instruments.issuers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    id_system: Mapped[str] = mapped_column(Text, nullable=False)
    id_value: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=text("now()"),
    )

    issuer: Mapped[Issuer] = relationship("Issuer", back_populates="identifiers")


class IssuerInstrumentLink(TimestampMixin, Base):
    """Explicit issuer↔instrument relationship with confirmation state."""

    __tablename__ = "issuer_instrument_links"
    __table_args__ = (
        CheckConstraint(
            f"confirmation_state IN {_CONFIRMATION_VALUES}",
            name="confirmation_state_vocabulary",
        ),
        {"schema": "instruments"},
    )

    issuer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("instruments.issuers.id", ondelete="CASCADE"),
        primary_key=True,
    )
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("instruments.instruments.id", ondelete="RESTRICT"),
        primary_key=True,
        index=True,
    )
    confirmation_state: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default=CONFIRMATION_STATE_PENDING,
        server_default=text(f"'{CONFIRMATION_STATE_PENDING}'"),
    )

    issuer: Mapped[Issuer] = relationship("Issuer", back_populates="instrument_links")
    instrument: Mapped[Instrument] = relationship("Instrument")
