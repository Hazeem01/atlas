"""SQLAlchemy WatchlistRepository (Stage 2 watchlist.watchlist_items)."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atlas.infrastructure.persistence.models import WatchlistItem
from atlas.modules.watchlist.domain.errors import AlreadyOnWatchlistError
from atlas.modules.watchlist.domain.models import WatchlistItemRecord


def _to_record(row: WatchlistItem) -> WatchlistItemRecord:
    return WatchlistItemRecord(
        id=row.id,
        user_id=row.user_id,
        instrument_id=row.instrument_id,
        created_at=row.created_at,
    )


class SqlAlchemyWatchlistRepository:
    """Per-user watchlist membership store. Queries always filter by user_id."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def list_for_user(self, user_id: UUID) -> list[WatchlistItemRecord]:
        stmt = (
            select(WatchlistItem)
            .where(WatchlistItem.user_id == user_id)
            .order_by(WatchlistItem.created_at.desc(), WatchlistItem.id.desc())
        )
        rows = self._session.execute(stmt).scalars().all()
        return [_to_record(row) for row in rows]

    def get_for_user(
        self,
        user_id: UUID,
        instrument_id: UUID,
    ) -> WatchlistItemRecord | None:
        stmt = select(WatchlistItem).where(
            WatchlistItem.user_id == user_id,
            WatchlistItem.instrument_id == instrument_id,
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_record(row) if row is not None else None

    def add(self, user_id: UUID, instrument_id: UUID) -> WatchlistItemRecord:
        existing = self.get_for_user(user_id, instrument_id)
        if existing is not None:
            raise AlreadyOnWatchlistError(instrument_id)

        row = WatchlistItem(user_id=user_id, instrument_id=instrument_id)
        try:
            with self._session.begin_nested():
                self._session.add(row)
                self._session.flush()
        except IntegrityError as exc:
            # Unique (user_id, instrument_id) is the final duplicate protection.
            raise AlreadyOnWatchlistError(instrument_id) from exc
        return _to_record(row)

    def remove(self, user_id: UUID, instrument_id: UUID) -> bool:
        stmt = select(WatchlistItem).where(
            WatchlistItem.user_id == user_id,
            WatchlistItem.instrument_id == instrument_id,
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        if row is None:
            return False
        self._session.delete(row)
        self._session.flush()
        return True
