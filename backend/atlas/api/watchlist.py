"""Watchlist HTTP routes (Tech Spec §14.2 /watchlist).

All endpoints require authentication. Ownership is derived exclusively from
the verified session principal — never from a client-supplied user_id.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, Field, model_validator

from atlas.api.deps import get_current_principal, get_watchlist_service
from atlas.api.errors import ApiError
from atlas.application.watchlist_service import WatchlistService
from atlas.modules.identity.domain import AuthenticatedPrincipal
from atlas.modules.instruments.domain.errors import (
    InstrumentNotFoundError,
    UnsupportedInstrumentError,
)
from atlas.modules.market_data.domain.errors import ProviderUnavailableError
from atlas.modules.market_data.domain.models import Quote
from atlas.modules.watchlist.domain.errors import (
    AlreadyOnWatchlistError,
    WatchlistItemNotFoundError,
)
from atlas.modules.watchlist.domain.models import WatchlistEntryView

router = APIRouter(prefix="/api/v1/watchlist", tags=["watchlist"])


class QuoteSummary(BaseModel):
    """Quote fields for watchlist display. Never labelled live/real-time."""

    availability: str
    price: Decimal | None = None
    currency: str | None = None
    as_of: str | None = None
    cadence: str | None = Field(
        default=None,
        description="DELAYED or EOD — never live/real-time",
    )
    is_delayed: bool | None = None
    source: str | None = None
    stale: bool = False


class WatchlistItemResponse(BaseModel):
    id: UUID
    instrument_id: UUID
    symbol: str
    name: str
    instrument_type: str
    created_at: str
    quote: QuoteSummary


class WatchlistResponse(BaseModel):
    items: list[WatchlistItemResponse]


class AddWatchlistItemRequest(BaseModel):
    """Accept either canonical instrument_id or ticker symbol (Tech Spec §14.2)."""

    model_config = {"extra": "forbid"}

    instrument_id: UUID | None = None
    symbol: str | None = Field(default=None, min_length=1, max_length=32)

    @model_validator(mode="after")
    def require_one_identifier(self) -> AddWatchlistItemRequest:
        has_id = self.instrument_id is not None
        has_symbol = self.symbol is not None and self.symbol.strip() != ""
        if has_id == has_symbol:
            raise ValueError("Provide exactly one of instrument_id or symbol.")
        return self

    def id_or_symbol(self) -> str:
        if self.instrument_id is not None:
            return str(self.instrument_id)
        assert self.symbol is not None
        return self.symbol.strip()


def _quote_summary(quote: Quote | None) -> QuoteSummary:
    if quote is None:
        return QuoteSummary(availability="MISSING", stale=False)
    return QuoteSummary(
        availability=quote.availability,
        price=quote.price,
        currency=quote.currency,
        as_of=quote.as_of.isoformat(),
        cadence=quote.cadence,
        is_delayed=quote.is_delayed,
        source=quote.source,
        stale=quote.availability == "STALE",
    )


def _item_response(entry: WatchlistEntryView) -> WatchlistItemResponse:
    return WatchlistItemResponse(
        id=entry.id,
        instrument_id=entry.instrument_id,
        symbol=entry.symbol,
        name=entry.name,
        instrument_type=entry.instrument_type,
        created_at=entry.created_at.isoformat(),
        quote=_quote_summary(entry.quote),
    )


def _map_watchlist_error(exc: Exception) -> None:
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
    if isinstance(exc, AlreadyOnWatchlistError):
        raise ApiError(
            409,
            "ALREADY_ON_WATCHLIST",
            "Instrument is already on the watchlist.",
            details={"instrument_id": str(exc.instrument_id)},
        ) from exc
    if isinstance(exc, WatchlistItemNotFoundError):
        raise ApiError(
            404,
            "WATCHLIST_ITEM_NOT_FOUND",
            "Watchlist item not found.",
        ) from exc
    if isinstance(exc, ProviderUnavailableError):
        raise ApiError(
            503,
            "PROVIDER_UNAVAILABLE",
            "Market data provider unavailable.",
        ) from exc
    raise exc


@router.get("", response_model=WatchlistResponse)
def get_watchlist(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    watchlist: Annotated[WatchlistService, Depends(get_watchlist_service)],
) -> WatchlistResponse:
    """List the authenticated user's watchlist (FR-12)."""
    try:
        entries = watchlist.list_items(principal.user_id)
    except (
        InstrumentNotFoundError,
        UnsupportedInstrumentError,
        ProviderUnavailableError,
    ) as exc:
        _map_watchlist_error(exc)
        raise  # pragma: no cover
    return WatchlistResponse(items=[_item_response(e) for e in entries])


@router.post(
    "/items",
    response_model=WatchlistItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_watchlist_item(
    body: AddWatchlistItemRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    watchlist: Annotated[WatchlistService, Depends(get_watchlist_service)],
) -> WatchlistItemResponse:
    """Add a supported EQUITY/ETF to the authenticated user's watchlist."""
    try:
        entry = watchlist.add(principal.user_id, body.id_or_symbol())
    except (
        InstrumentNotFoundError,
        UnsupportedInstrumentError,
        AlreadyOnWatchlistError,
        ProviderUnavailableError,
    ) as exc:
        _map_watchlist_error(exc)
        raise  # pragma: no cover
    return _item_response(entry)


@router.delete(
    "/items/{id_or_symbol}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def remove_watchlist_item(
    id_or_symbol: str,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    watchlist: Annotated[WatchlistService, Depends(get_watchlist_service)],
) -> Response:
    """Remove an instrument from the authenticated user's watchlist only."""
    try:
        watchlist.remove(principal.user_id, id_or_symbol)
    except (
        InstrumentNotFoundError,
        UnsupportedInstrumentError,
        WatchlistItemNotFoundError,
        ProviderUnavailableError,
    ) as exc:
        _map_watchlist_error(exc)
        raise  # pragma: no cover
    return Response(status_code=status.HTTP_204_NO_CONTENT)
