"""Instrument HTTP routes (Tech Spec §14.2 /instruments).

All endpoints require authentication. Instrument reference data is shared;
identity always comes from the verified session — never a client user_id.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from atlas.api.deps import get_current_principal, get_instrument_service, get_market_data_service
from atlas.api.errors import ApiError
from atlas.api.rate_limits import enforce_user_rate_limit
from atlas.application.instrument_service import InstrumentService
from atlas.application.market_data_service import MarketDataService
from atlas.config import Settings, get_settings
from atlas.modules.identity.domain import AuthenticatedPrincipal
from atlas.modules.instruments.domain.errors import (
    InstrumentNotFoundError,
    UnsupportedInstrumentError,
)
from atlas.modules.instruments.domain.models import InstrumentRecord
from atlas.modules.market_data.domain.errors import (
    MalformedProviderResponseError,
    ProviderUnavailableError,
)
from atlas.modules.market_data.domain.models import MarketDataProviderInfo, Quote

router = APIRouter(prefix="/api/v1/instruments", tags=["instruments"])


class InstrumentListItem(BaseModel):
    id: UUID
    symbol: str
    name: str
    instrument_type: str


class InstrumentSearchResponse(BaseModel):
    items: list[InstrumentListItem]


class QuoteSummary(BaseModel):
    """Quote fields for instrument detail. Never labelled live/real-time."""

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


class MarketDataProviderSummary(BaseModel):
    """Provider source/capability metadata. Never includes credentials.

    ``non_production_notice`` is populated only while the selected adapter
    declares itself non-production, so the UI never hard-codes a provider name
    and a future production adapter cannot inherit fixture warnings.
    """

    source: str
    is_production: bool
    non_production_notice: str | None = None


class InstrumentDetailResponse(BaseModel):
    id: UUID
    symbol: str
    name: str
    instrument_type: str
    exchange: str | None = None
    currency: str
    profile: dict[str, Any] | None = None
    quote: QuoteSummary
    market_data_provider: MarketDataProviderSummary


def _list_item(record: InstrumentRecord) -> InstrumentListItem:
    return InstrumentListItem(
        id=record.id,
        symbol=record.symbol,
        name=record.name,
        instrument_type=record.instrument_type,
    )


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


def _detail(
    record: InstrumentRecord,
    quote: Quote | None,
    provider: MarketDataProviderInfo,
) -> InstrumentDetailResponse:
    return InstrumentDetailResponse(
        id=record.id,
        symbol=record.symbol,
        name=record.name,
        instrument_type=record.instrument_type,
        exchange=record.exchange,
        currency=record.currency,
        profile=record.profile,
        quote=_quote_summary(quote),
        market_data_provider=MarketDataProviderSummary(
            source=provider.source,
            is_production=provider.is_production,
            non_production_notice=provider.non_production_notice,
        ),
    )


def _map_instrument_error(exc: Exception) -> None:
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
    if isinstance(exc, MalformedProviderResponseError):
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


@router.get("", response_model=InstrumentSearchResponse)
def search_instruments(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    instruments: Annotated[InstrumentService, Depends(get_instrument_service)],
    settings: Annotated[Settings, Depends(get_settings)],
    query: Annotated[str, Query(min_length=1, max_length=128)],
    limit: Annotated[int, Query(ge=1, le=50)] = 25,
) -> InstrumentSearchResponse:
    """Search active EQUITY/ETF instruments by ticker or name."""
    enforce_user_rate_limit(
        settings=settings,
        action="instrument_search",
        user_id=principal.user_id,
        limit=settings.instrument_search_rate_limit_attempts,
        window_seconds=settings.instrument_search_rate_limit_window_seconds,
    )
    items = instruments.search(query, limit=limit)
    return InstrumentSearchResponse(items=[_list_item(i) for i in items])


@router.get("/{id_or_symbol}", response_model=InstrumentDetailResponse)
def get_instrument(
    id_or_symbol: str,
    _principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    instruments: Annotated[InstrumentService, Depends(get_instrument_service)],
    market_data: Annotated[MarketDataService, Depends(get_market_data_service)],
) -> InstrumentDetailResponse:
    """Instrument profile + quote availability (no fabricated prices)."""
    try:
        record = instruments.get_by_id_or_symbol(id_or_symbol)
        quote = market_data.try_quote_for_instrument(record)
        provider = market_data.provider_info()
    except (
        InstrumentNotFoundError,
        UnsupportedInstrumentError,
        MalformedProviderResponseError,
        ProviderUnavailableError,
    ) as exc:
        _map_instrument_error(exc)
        raise  # pragma: no cover — _map always raises
    return _detail(record, quote, provider)
