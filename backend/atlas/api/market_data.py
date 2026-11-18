"""Market-data HTTP routes (Tech Spec §14.2 /market-data).

Authenticated. Responses never claim live/real-time. Fixture source is
`fixture-dev` and is not production market data (D3 open).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from atlas.api.deps import get_current_principal, get_market_data_service
from atlas.api.errors import ApiError
from atlas.application.market_data_service import MarketDataService
from atlas.modules.identity.domain import AuthenticatedPrincipal
from atlas.modules.instruments.domain.errors import (
    InstrumentNotFoundError,
    UnsupportedInstrumentError,
)
from atlas.modules.market_data.domain.errors import (
    HistoryUnavailableError,
    InstrumentNotSupportedByProviderError,
    MalformedProviderResponseError,
    ProviderUnavailableError,
    QuoteUnavailableError,
)
from atlas.modules.market_data.domain.models import PriceHistory, Quote

router = APIRouter(prefix="/api/v1/market-data", tags=["market-data"])


class QuoteResponse(BaseModel):
    instrument_id: UUID
    symbol: str
    price: Decimal
    currency: str = Field(description="USD for v0.1")
    as_of: str
    is_delayed: bool
    cadence: str = Field(description="DELAYED or EOD — never live/real-time")
    availability: str
    source: str
    stale: bool = False


class HistoryPointResponse(BaseModel):
    session_date: date
    close: Decimal
    open: Decimal | None = None
    high: Decimal | None = None
    low: Decimal | None = None
    volume: Decimal | None = None


class HistoryResponse(BaseModel):
    instrument_id: UUID
    symbol: str
    currency: str
    adjustment_policy: str
    source: str
    range_start: date
    range_end: date
    points: list[HistoryPointResponse]


def _quote_response(quote: Quote) -> QuoteResponse:
    return QuoteResponse(
        instrument_id=quote.instrument_id,
        symbol=quote.symbol,
        price=quote.price,
        currency=quote.currency,
        as_of=quote.as_of.isoformat(),
        is_delayed=quote.is_delayed,
        cadence=quote.cadence,
        availability=quote.availability,
        source=quote.source,
        stale=quote.availability == "STALE",
    )


def _history_response(history: PriceHistory) -> HistoryResponse:
    return HistoryResponse(
        instrument_id=history.instrument_id,
        symbol=history.symbol,
        currency=history.currency,
        adjustment_policy=history.adjustment_policy,
        source=history.source,
        range_start=history.range_start,
        range_end=history.range_end,
        points=[
            HistoryPointResponse(
                session_date=p.session_date,
                close=p.close,
                open=p.open,
                high=p.high,
                low=p.low,
                volume=p.volume,
            )
            for p in history.points
        ],
    )


def _map_error(exc: Exception) -> None:
    if isinstance(exc, InstrumentNotFoundError):
        raise ApiError(
            404,
            "NOT_IN_UNIVERSE",
            "Instrument not found in the supported universe.",
        ) from exc
    if isinstance(exc, UnsupportedInstrumentError):
        raise ApiError(
            404,
            "UNSUPPORTED_INSTRUMENT",
            "Instrument class is not supported in v0.1.",
            details={"instrument_type": exc.instrument_type},
        ) from exc
    if isinstance(exc, (QuoteUnavailableError, HistoryUnavailableError)):
        raise ApiError(
            404,
            "NO_DATA",
            "Market data is not available for this instrument.",
        ) from exc
    if isinstance(exc, InstrumentNotSupportedByProviderError):
        raise ApiError(
            404,
            "UNSUPPORTED_INSTRUMENT",
            "The market-data provider does not support this instrument.",
        ) from exc
    if isinstance(exc, MalformedProviderResponseError):
        # A malformed payload is a provider *data* fault, not an outage, and must
        # not be reported as downtime. No payload content is echoed back.
        raise ApiError(
            502,
            "PROVIDER_RESPONSE_INVALID",
            "Market data provider returned an unusable response.",
        ) from exc
    if isinstance(exc, ProviderUnavailableError):
        raise ApiError(
            503,
            "PROVIDER_UNAVAILABLE",
            "Market data provider unavailable.",
        ) from exc
    raise exc


@router.get("/quotes/{id_or_symbol}", response_model=QuoteResponse)
def get_quote(
    id_or_symbol: str,
    _principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    market_data: Annotated[MarketDataService, Depends(get_market_data_service)],
) -> QuoteResponse:
    """Latest delayed/EOD quote. Never labelled live or real-time."""
    try:
        quote = market_data.get_quote(id_or_symbol)
    except (
        InstrumentNotFoundError,
        UnsupportedInstrumentError,
        QuoteUnavailableError,
        InstrumentNotSupportedByProviderError,
        MalformedProviderResponseError,
        ProviderUnavailableError,
    ) as exc:
        _map_error(exc)
        raise  # pragma: no cover
    return _quote_response(quote)


@router.get("/history/{id_or_symbol}", response_model=HistoryResponse)
def get_history(
    id_or_symbol: str,
    _principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    market_data: Annotated[MarketDataService, Depends(get_market_data_service)],
    from_date: Annotated[date, Query(alias="from")],
    to_date: Annotated[date, Query(alias="to")],
) -> HistoryResponse:
    """Historical closes for a labelled date range (adjustment policy included)."""
    if to_date < from_date:
        raise ApiError(400, "VALIDATION", "Invalid request.")
    try:
        history = market_data.get_history(id_or_symbol, from_date, to_date)
    except (
        InstrumentNotFoundError,
        UnsupportedInstrumentError,
        HistoryUnavailableError,
        InstrumentNotSupportedByProviderError,
        MalformedProviderResponseError,
        ProviderUnavailableError,
    ) as exc:
        _map_error(exc)
        raise  # pragma: no cover
    return _history_response(history)
