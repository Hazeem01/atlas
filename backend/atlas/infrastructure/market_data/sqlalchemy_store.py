"""SQLAlchemy MarketDataStore for Stage 2 market_quotes / market_price_history."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from atlas.infrastructure.persistence.models import Instrument, MarketPriceHistory, MarketQuote
from atlas.modules.market_data.domain.freshness import availability_for_as_of
from atlas.modules.market_data.domain.models import (
    AdjustmentPolicy,
    HistoryPoint,
    PriceHistory,
    Quote,
    QuoteCadence,
)
from atlas.shared.time import utc_now


def _cadence_from_delayed(is_delayed: bool) -> QuoteCadence:
    return "DELAYED" if is_delayed else "EOD"


def _as_adjustment_policy(value: str) -> AdjustmentPolicy:
    if value in ("SPLIT_ADJUSTED", "UNADJUSTED"):
        return cast(AdjustmentPolicy, value)
    # Unknown policies remain labelled strings for forward compatibility.
    return cast(AdjustmentPolicy, value)


def _row_to_quote(row: MarketQuote, symbol: str) -> Quote:
    """Rebuild a Quote from a persisted row.

    ``market_quotes`` stores ``is_delayed`` rather than the full cadence, and has
    no column for ``provider_native_as_of`` or provider metadata, so a quote read
    back from storage alone cannot carry that provenance. Freshness is
    recomputed against the cadence implied by the stored flag; see
    docs/engineering/STAGE-13-PREIMPLEMENTATION-REMEDIATION.md for the documented
    (not yet applied) migration that would make persistence lossless.
    """
    cadence = _cadence_from_delayed(row.is_delayed)
    return Quote(
        instrument_id=row.instrument_id,
        symbol=symbol,
        price=row.price,
        currency=row.currency,
        as_of=row.as_of,
        observed_at=row.observed_at,
        source=row.source,
        is_delayed=row.is_delayed,
        cadence=cadence,
        availability=availability_for_as_of(row.as_of, cadence),
    )


class SqlAlchemyMarketDataStore:
    """Persist normalised provider data with source + temporal metadata."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def append_quote(self, quote: Quote) -> Quote:
        """Append an observation and return it without losing provenance.

        ``market_quotes`` is intentionally append-only with no unique key, so
        repeated delayed observations from the same source coexist. The returned
        quote is the caller's own value object, so ``cadence``,
        ``provider_native_as_of`` and provider metadata survive the write even
        though the current columns cannot store all three.
        """
        row = MarketQuote(
            instrument_id=quote.instrument_id,
            price=quote.price,
            currency=quote.currency,
            as_of=quote.as_of,
            observed_at=quote.observed_at,
            source=quote.source,
            is_delayed=quote.is_delayed,
        )
        self._session.add(row)
        self._session.flush()
        return quote

    def latest_quote(self, instrument_id: UUID) -> Quote | None:
        stmt = (
            select(MarketQuote, Instrument.symbol)
            .join(Instrument, Instrument.id == MarketQuote.instrument_id)
            .where(MarketQuote.instrument_id == instrument_id)
            .order_by(MarketQuote.as_of.desc())
            .limit(1)
        )
        result = self._session.execute(stmt).first()
        if result is None:
            return None
        row, symbol = result
        return _row_to_quote(row, symbol)

    def latest_quotes(
        self,
        instrument_ids: Sequence[UUID],
        *,
        max_age: timedelta | None = None,
    ) -> Mapping[UUID, Quote]:
        """Newest persisted quote per instrument in a single query.

        Backs the read-through quote cache. Filtering on ``observed_at`` keeps
        the TTL a property of when Atlas fetched the price, independent of the
        vendor's ``as_of`` delay labelling.
        """
        ids = list(dict.fromkeys(instrument_ids))
        if not ids:
            return {}
        stmt = (
            select(MarketQuote, Instrument.symbol)
            .join(Instrument, Instrument.id == MarketQuote.instrument_id)
            .where(MarketQuote.instrument_id.in_(ids))
            .order_by(MarketQuote.instrument_id, MarketQuote.observed_at.desc())
        )
        if max_age is not None:
            stmt = stmt.where(MarketQuote.observed_at >= utc_now() - max_age)
        newest: dict[UUID, Quote] = {}
        for row, symbol in self._session.execute(stmt).all():
            if row.instrument_id in newest:
                continue
            newest[row.instrument_id] = _row_to_quote(row, symbol)
        return newest

    def upsert_history(self, history: PriceHistory) -> PriceHistory:
        observed_at = utc_now()
        for point in history.points:
            stmt = (
                insert(MarketPriceHistory)
                .values(
                    instrument_id=history.instrument_id,
                    session_date=point.session_date,
                    open=point.open,
                    high=point.high,
                    low=point.low,
                    close=point.close,
                    volume=point.volume,
                    adjustment_policy=history.adjustment_policy,
                    observed_at=observed_at,
                    source=history.source,
                )
                .on_conflict_do_update(
                    constraint="uq_market_price_history_instrument_session_policy_source",
                    set_={
                        "open": point.open,
                        "high": point.high,
                        "low": point.low,
                        "close": point.close,
                        "volume": point.volume,
                        "observed_at": observed_at,
                    },
                )
            )
            self._session.execute(stmt)
        self._session.flush()
        loaded = self.get_history(
            history.instrument_id,
            history.range_start,
            history.range_end,
            adjustment_policy=history.adjustment_policy,
            source=history.source,
        )
        if loaded is None:
            # Reachable only if the rows we just wrote are not readable back;
            # a bare assert would vanish under `python -O`.
            msg = (
                f"History upsert for instrument {history.instrument_id} could not be "
                "read back from market_data.market_price_history"
            )
            raise RuntimeError(msg)
        return loaded

    def get_history(
        self,
        instrument_id: UUID,
        start: date,
        end: date,
        *,
        adjustment_policy: str,
        source: str,
    ) -> PriceHistory | None:
        symbol_row = self._session.get(Instrument, instrument_id)
        if symbol_row is None:
            return None
        stmt = (
            select(MarketPriceHistory)
            .where(
                MarketPriceHistory.instrument_id == instrument_id,
                MarketPriceHistory.session_date >= start,
                MarketPriceHistory.session_date <= end,
                MarketPriceHistory.adjustment_policy == adjustment_policy,
                MarketPriceHistory.source == source,
            )
            .order_by(MarketPriceHistory.session_date)
        )
        rows = self._session.execute(stmt).scalars().all()
        if not rows:
            return None
        points = tuple(
            HistoryPoint(
                session_date=row.session_date,
                close=row.close,
                open=row.open,
                high=row.high,
                low=row.low,
                volume=row.volume,
            )
            for row in rows
        )
        return PriceHistory(
            instrument_id=instrument_id,
            symbol=symbol_row.symbol,
            currency=symbol_row.currency,
            adjustment_policy=_as_adjustment_policy(adjustment_policy),
            source=source,
            range_start=start,
            range_end=end,
            points=points,
        )
