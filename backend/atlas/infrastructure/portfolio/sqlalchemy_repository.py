"""SQLAlchemy PortfolioRepository (Stage 2 portfolio.portfolios / holdings)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atlas.infrastructure.persistence.models import Holding, Portfolio
from atlas.modules.portfolio.domain.errors import (
    DuplicateHoldingError,
    HoldingNotFoundError,
)
from atlas.modules.portfolio.domain.models import HoldingRecord, PortfolioRecord
from atlas.shared.currency import USD


def _portfolio_record(row: Portfolio) -> PortfolioRecord:
    return PortfolioRecord(
        id=row.id,
        user_id=row.user_id,
        base_currency=row.base_currency,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _holding_record(row: Holding) -> HoldingRecord:
    return HoldingRecord(
        id=row.id,
        portfolio_id=row.portfolio_id,
        instrument_id=row.instrument_id,
        quantity=row.quantity,
        average_cost=row.average_cost,
        acquired_on=row.acquired_on,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class SqlAlchemyPortfolioRepository:
    """One portfolio per user. Queries always filter by ownership."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_for_user(self, user_id: UUID) -> PortfolioRecord | None:
        stmt = select(Portfolio).where(Portfolio.user_id == user_id)
        row = self._session.execute(stmt).scalar_one_or_none()
        return _portfolio_record(row) if row is not None else None

    def get_or_create_for_user(self, user_id: UUID) -> PortfolioRecord:
        existing = self.get_for_user(user_id)
        if existing is not None:
            return existing

        row = Portfolio(user_id=user_id, base_currency=USD)
        try:
            with self._session.begin_nested():
                self._session.add(row)
                self._session.flush()
        except IntegrityError:
            # Concurrent create race — UNIQUE(user_id) wins; reload.
            existing = self.get_for_user(user_id)
            if existing is not None:
                return existing
            raise
        return _portfolio_record(row)

    def list_holdings(self, portfolio_id: UUID) -> list[HoldingRecord]:
        stmt = (
            select(Holding)
            .where(Holding.portfolio_id == portfolio_id)
            .order_by(Holding.created_at.asc(), Holding.id.asc())
        )
        rows = self._session.execute(stmt).scalars().all()
        return [_holding_record(row) for row in rows]

    def get_holding_for_user(
        self,
        user_id: UUID,
        holding_id: UUID,
    ) -> HoldingRecord | None:
        stmt = (
            select(Holding)
            .join(Portfolio, Holding.portfolio_id == Portfolio.id)
            .where(Holding.id == holding_id, Portfolio.user_id == user_id)
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        return _holding_record(row) if row is not None else None

    def add_holding(
        self,
        portfolio_id: UUID,
        instrument_id: UUID,
        quantity: Decimal,
        average_cost: Decimal | None,
        acquired_on: date | None,
    ) -> HoldingRecord:
        row = Holding(
            portfolio_id=portfolio_id,
            instrument_id=instrument_id,
            quantity=quantity,
            average_cost=average_cost,
            acquired_on=acquired_on,
        )
        try:
            with self._session.begin_nested():
                self._session.add(row)
                self._session.flush()
        except IntegrityError as exc:
            raise DuplicateHoldingError(instrument_id) from exc
        return _holding_record(row)

    def update_holding(
        self,
        user_id: UUID,
        holding_id: UUID,
        *,
        quantity: Decimal,
        average_cost: Decimal | None,
        acquired_on: date | None,
    ) -> HoldingRecord:
        stmt = (
            select(Holding)
            .join(Portfolio, Holding.portfolio_id == Portfolio.id)
            .where(Holding.id == holding_id, Portfolio.user_id == user_id)
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        if row is None:
            raise HoldingNotFoundError(holding_id)
        row.quantity = quantity
        row.average_cost = average_cost
        row.acquired_on = acquired_on
        self._session.flush()
        return _holding_record(row)

    def delete_holding(self, user_id: UUID, holding_id: UUID) -> bool:
        stmt = (
            select(Holding)
            .join(Portfolio, Holding.portfolio_id == Portfolio.id)
            .where(Holding.id == holding_id, Portfolio.user_id == user_id)
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        if row is None:
            return False
        self._session.delete(row)
        self._session.flush()
        return True
