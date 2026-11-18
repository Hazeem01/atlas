"""SQLAlchemy IssuerRepository — Atlas issuer identity store."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atlas.infrastructure.persistence.models.issuers import (
    Issuer,
    IssuerIdentifier,
    IssuerInstrumentLink,
)
from atlas.modules.issuers.domain.confirmation import (
    CONFIRMATION_STATE_CONFIRMED,
    CONFIRMATION_STATE_PENDING,
    require_confirmation_state,
)
from atlas.modules.issuers.domain.errors import (
    DuplicateIssuerIdentifierError,
    DuplicateIssuerInstrumentLinkError,
    InvalidIssuerIdentifierError,
    IssuerInstrumentLinkNotFoundError,
    IssuerNotFoundError,
)
from atlas.modules.issuers.domain.identifier_systems import require_identifier_system
from atlas.modules.issuers.domain.models import (
    IssuerIdentifierRecord,
    IssuerInstrumentLinkRecord,
    IssuerRecord,
)
from atlas.shared.time import utc_now


def _issuer_record(row: Issuer) -> IssuerRecord:
    return IssuerRecord(
        id=row.id,
        name=row.name,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _identifier_record(row: IssuerIdentifier) -> IssuerIdentifierRecord:
    return IssuerIdentifierRecord(
        id=row.id,
        issuer_id=row.issuer_id,
        id_system=row.id_system,
        id_value=row.id_value,
        created_at=row.created_at,
    )


def _link_record(row: IssuerInstrumentLink) -> IssuerInstrumentLinkRecord:
    return IssuerInstrumentLinkRecord(
        issuer_id=row.issuer_id,
        instrument_id=row.instrument_id,
        confirmation_state=row.confirmation_state,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _normalize_name(name: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("issuer name must not be blank")
    return cleaned


def _normalize_id_value(id_value: str) -> str:
    cleaned = id_value.strip()
    if not cleaned:
        raise InvalidIssuerIdentifierError("identifier value must not be blank")
    return cleaned


class SqlAlchemyIssuerRepository:
    """Canonical issuer identity store. CIK/ticker never become the PK."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create_issuer(self, *, name: str) -> IssuerRecord:
        row = Issuer(name=_normalize_name(name))
        self._session.add(row)
        self._session.flush()
        return _issuer_record(row)

    def get_by_id(self, issuer_id: UUID) -> IssuerRecord | None:
        row = self._session.get(Issuer, issuer_id)
        return _issuer_record(row) if row is not None else None

    def add_identifier(
        self,
        *,
        issuer_id: UUID,
        id_system: str,
        id_value: str,
    ) -> IssuerIdentifierRecord:
        system = require_identifier_system(id_system)
        value = _normalize_id_value(id_value)
        if self.get_by_id(issuer_id) is None:
            raise IssuerNotFoundError(issuer_id)

        row = IssuerIdentifier(
            issuer_id=issuer_id,
            id_system=system,
            id_value=value,
        )
        try:
            with self._session.begin_nested():
                self._session.add(row)
                self._session.flush()
        except IntegrityError as exc:
            detail = str(exc.orig) if exc.orig is not None else str(exc)
            if "uq_issuer_identifiers_system_value" in detail:
                raise DuplicateIssuerIdentifierError(
                    system,
                    value,
                    "identifier already bound to an issuer",
                ) from exc
            if "uq_issuer_identifiers_issuer_system" in detail:
                raise DuplicateIssuerIdentifierError(
                    system,
                    value,
                    "issuer already has an identifier for this system",
                ) from exc
            raise
        return _identifier_record(row)

    def get_identifier(
        self,
        *,
        id_system: str,
        id_value: str,
    ) -> IssuerIdentifierRecord | None:
        system = require_identifier_system(id_system)
        value = _normalize_id_value(id_value)
        row = self._session.execute(
            select(IssuerIdentifier).where(
                IssuerIdentifier.id_system == system,
                IssuerIdentifier.id_value == value,
            )
        ).scalar_one_or_none()
        return _identifier_record(row) if row is not None else None

    def link_instrument(
        self,
        *,
        issuer_id: UUID,
        instrument_id: UUID,
        confirmation_state: str = CONFIRMATION_STATE_PENDING,
    ) -> IssuerInstrumentLinkRecord:
        state = require_confirmation_state(confirmation_state)
        if self.get_by_id(issuer_id) is None:
            raise IssuerNotFoundError(issuer_id)

        row = IssuerInstrumentLink(
            issuer_id=issuer_id,
            instrument_id=instrument_id,
            confirmation_state=state,
        )
        try:
            with self._session.begin_nested():
                self._session.add(row)
                self._session.flush()
        except IntegrityError as exc:
            detail = str(exc.orig) if exc.orig is not None else str(exc)
            if "pk_issuer_instrument_links" in detail:
                raise DuplicateIssuerInstrumentLinkError(issuer_id, instrument_id) from exc
            raise
        return _link_record(row)

    def confirm_link(
        self,
        *,
        issuer_id: UUID,
        instrument_id: UUID,
    ) -> IssuerInstrumentLinkRecord:
        row = self._session.get(IssuerInstrumentLink, (issuer_id, instrument_id))
        if row is None:
            raise IssuerInstrumentLinkNotFoundError(issuer_id, instrument_id)
        row.confirmation_state = CONFIRMATION_STATE_CONFIRMED
        row.updated_at = utc_now()
        self._session.flush()
        return _link_record(row)

    def get_link(
        self,
        *,
        issuer_id: UUID,
        instrument_id: UUID,
    ) -> IssuerInstrumentLinkRecord | None:
        row = self._session.get(IssuerInstrumentLink, (issuer_id, instrument_id))
        return _link_record(row) if row is not None else None

    def list_links_for_issuer(
        self,
        issuer_id: UUID,
        *,
        confirmed_only: bool = False,
    ) -> list[IssuerInstrumentLinkRecord]:
        stmt = select(IssuerInstrumentLink).where(IssuerInstrumentLink.issuer_id == issuer_id)
        if confirmed_only:
            stmt = stmt.where(
                IssuerInstrumentLink.confirmation_state == CONFIRMATION_STATE_CONFIRMED
            )
        rows = (
            self._session.execute(stmt.order_by(IssuerInstrumentLink.instrument_id)).scalars().all()
        )
        return [_link_record(row) for row in rows]

    def list_confirmed_issuers_for_instrument(
        self,
        instrument_id: UUID,
    ) -> list[IssuerRecord]:
        stmt = (
            select(Issuer)
            .join(
                IssuerInstrumentLink,
                IssuerInstrumentLink.issuer_id == Issuer.id,
            )
            .where(
                IssuerInstrumentLink.instrument_id == instrument_id,
                IssuerInstrumentLink.confirmation_state == CONFIRMATION_STATE_CONFIRMED,
            )
            .order_by(Issuer.id)
        )
        rows = self._session.execute(stmt).scalars().all()
        return [_issuer_record(row) for row in rows]
