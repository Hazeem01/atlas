"""Portfolio HTTP routes (Tech Spec §14.2 /portfolio).

All endpoints require authentication. Ownership is derived exclusively from
the verified session principal — never from a client-supplied user_id.
Weights, market value, and P&L are server-computed via the calculation kernel.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field, field_validator, model_validator

from atlas.api.deps import get_current_principal, get_portfolio_service
from atlas.api.errors import ApiError
from atlas.application.portfolio_service import PortfolioService
from atlas.modules.identity.domain import AuthenticatedPrincipal
from atlas.modules.instruments.domain.errors import (
    InstrumentNotFoundError,
    UnsupportedInstrumentError,
)
from atlas.modules.market_data.domain.models import Quote
from atlas.modules.portfolio.domain.errors import (
    DuplicateHoldingError,
    HoldingNotFoundError,
    InvalidAverageCostError,
)
from atlas.modules.portfolio.domain.holdings import InvalidHoldingQuantityError
from atlas.modules.portfolio.domain.models import HoldingView, PortfolioView

router = APIRouter(prefix="/api/v1/portfolio", tags=["portfolio"])


def _reject_non_finite_decimal(value: Decimal, *, field: str) -> Decimal:
    if not value.is_finite():
        raise ValueError(f"{field} must be a finite number")
    return value


class InstrumentSummary(BaseModel):
    id: UUID
    symbol: str
    name: str
    instrument_type: str


class PriceSummary(BaseModel):
    value: Decimal
    currency: str
    as_of: str
    stale: bool
    cadence: str | None = Field(
        default=None,
        description="DELAYED or EOD — never live/real-time",
    )
    source: str | None = None


class HoldingResponse(BaseModel):
    id: UUID
    instrument: InstrumentSummary
    quantity: Decimal
    average_cost: Decimal | None
    acquired_on: date | None
    price: PriceSummary | None
    market_value: Decimal | None
    weight: Decimal | None
    unrealised_pnl: Decimal | None = Field(
        default=None,
        description=(
            "Unrealised P&L versus user-entered average cost only "
            "(not audited performance, TWR, or benchmark return)."
        ),
    )
    pricing_status: Literal["PRICED", "MISSING_PRICE"]
    pricing_reason: str | None = None


class PortfolioMeta(BaseModel):
    id: UUID
    base_currency: Literal["USD"]


class ConcentrationResponse(BaseModel):
    """Thin concentration — largest holding weight, not a risk model."""

    largest_weight: Decimal | None
    holding_count: int
    priced_holding_count: int


class PortfolioTotals(BaseModel):
    total_priced_market_value: Decimal
    concentration: ConcentrationResponse


class PortfolioResponse(BaseModel):
    portfolio: PortfolioMeta
    as_of: str | None
    holdings: list[HoldingResponse]
    totals: PortfolioTotals
    valuation_note: str


class AddHoldingRequest(BaseModel):
    """Accept instrument_id or ticker, plus quantity and optional cost/date."""

    model_config = {"extra": "forbid"}

    instrument_id: UUID | None = None
    symbol: str | None = Field(default=None, min_length=1, max_length=32)
    quantity: Decimal
    average_cost: Decimal | None = None
    acquired_on: date | None = None

    @field_validator("quantity")
    @classmethod
    def quantity_must_be_finite(cls, value: Decimal) -> Decimal:
        return _reject_non_finite_decimal(value, field="quantity")

    @field_validator("average_cost")
    @classmethod
    def average_cost_must_be_finite(cls, value: Decimal | None) -> Decimal | None:
        if value is None:
            return None
        return _reject_non_finite_decimal(value, field="average_cost")

    @model_validator(mode="after")
    def require_one_identifier(self) -> AddHoldingRequest:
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


class PatchHoldingRequest(BaseModel):
    """Edit quantity / average cost / acquired-on. Instrument is immutable."""

    model_config = {"extra": "forbid"}

    quantity: Decimal
    average_cost: Decimal | None = None
    acquired_on: date | None = None

    @field_validator("quantity")
    @classmethod
    def quantity_must_be_finite(cls, value: Decimal) -> Decimal:
        return _reject_non_finite_decimal(value, field="quantity")

    @field_validator("average_cost")
    @classmethod
    def average_cost_must_be_finite(cls, value: Decimal | None) -> Decimal | None:
        if value is None:
            return None
        return _reject_non_finite_decimal(value, field="average_cost")


def _price_summary(quote: Quote) -> PriceSummary:
    return PriceSummary(
        value=quote.price,
        currency=quote.currency,
        as_of=quote.as_of.isoformat(),
        stale=quote.availability == "STALE",
        cadence=quote.cadence,
        source=quote.source,
    )


def _holding_response(view: HoldingView) -> HoldingResponse:
    return HoldingResponse(
        id=view.id,
        instrument=InstrumentSummary(
            id=view.instrument_id,
            symbol=view.symbol,
            name=view.name,
            instrument_type=view.instrument_type,
        ),
        quantity=view.quantity,
        average_cost=view.average_cost,
        acquired_on=view.acquired_on,
        price=_price_summary(view.quote) if view.quote is not None else None,
        market_value=view.market_value,
        weight=view.weight,
        unrealised_pnl=view.unrealised_pnl,
        pricing_status=view.pricing_status,
        pricing_reason=view.pricing_reason,
    )


def _portfolio_response(view: PortfolioView) -> PortfolioResponse:
    return PortfolioResponse(
        portfolio=PortfolioMeta(
            id=view.portfolio.id,
            base_currency="USD",
        ),
        as_of=view.as_of.isoformat() if view.as_of is not None else None,
        holdings=[_holding_response(h) for h in view.holdings],
        totals=PortfolioTotals(
            total_priced_market_value=view.total_priced_market_value,
            concentration=ConcentrationResponse(
                largest_weight=view.concentration.largest_weight,
                holding_count=view.concentration.holding_count,
                priced_holding_count=view.concentration.priced_holding_count,
            ),
        ),
        valuation_note=view.valuation_note,
    )


def _map_portfolio_error(exc: Exception) -> None:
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
    if isinstance(exc, DuplicateHoldingError):
        raise ApiError(
            409,
            "DUPLICATE_HOLDING",
            "Instrument is already held in the portfolio.",
            details={"instrument_id": str(exc.instrument_id)},
        ) from exc
    if isinstance(exc, HoldingNotFoundError):
        raise ApiError(
            404,
            "HOLDING_NOT_FOUND",
            "Holding not found.",
        ) from exc
    if isinstance(exc, InvalidHoldingQuantityError):
        raise ApiError(
            400,
            "INVALID_QUANTITY",
            "Quantity must be greater than zero (long-only).",
        ) from exc
    if isinstance(exc, InvalidAverageCostError):
        raise ApiError(
            400,
            "INVALID_AVERAGE_COST",
            "Average cost must be greater than zero when supplied.",
        ) from exc
    raise exc


_PORTFOLIO_ERRORS = (
    InstrumentNotFoundError,
    UnsupportedInstrumentError,
    DuplicateHoldingError,
    HoldingNotFoundError,
    InvalidHoldingQuantityError,
    InvalidAverageCostError,
)


@router.get("", response_model=PortfolioResponse)
def get_portfolio(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    portfolio: Annotated[PortfolioService, Depends(get_portfolio_service)],
) -> PortfolioResponse:
    """Return the authenticated user's manually maintained portfolio + snapshot."""
    try:
        view = portfolio.get_portfolio(principal.user_id)
    except _PORTFOLIO_ERRORS as exc:
        _map_portfolio_error(exc)
        raise  # pragma: no cover
    return _portfolio_response(view)


@router.post(
    "/holdings",
    response_model=PortfolioResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_holding(
    body: AddHoldingRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    portfolio: Annotated[PortfolioService, Depends(get_portfolio_service)],
) -> PortfolioResponse:
    """Add a long-only holding to the authenticated user's single portfolio."""
    try:
        view = portfolio.add_holding(
            principal.user_id,
            body.id_or_symbol(),
            body.quantity,
            average_cost=body.average_cost,
            acquired_on=body.acquired_on,
        )
    except _PORTFOLIO_ERRORS as exc:
        _map_portfolio_error(exc)
        raise  # pragma: no cover
    return _portfolio_response(view)


@router.patch(
    "/holdings/{holding_id}",
    response_model=PortfolioResponse,
)
def patch_holding(
    holding_id: UUID,
    body: PatchHoldingRequest,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    portfolio: Annotated[PortfolioService, Depends(get_portfolio_service)],
) -> PortfolioResponse:
    """Edit quantity, average cost, and acquired-on for an owned holding."""
    try:
        view = portfolio.update_holding(
            principal.user_id,
            holding_id,
            quantity=body.quantity,
            average_cost=body.average_cost,
            acquired_on=body.acquired_on,
        )
    except _PORTFOLIO_ERRORS as exc:
        _map_portfolio_error(exc)
        raise  # pragma: no cover
    return _portfolio_response(view)


@router.delete(
    "/holdings/{holding_id}",
    response_model=PortfolioResponse,
)
def delete_holding(
    holding_id: UUID,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
    portfolio: Annotated[PortfolioService, Depends(get_portfolio_service)],
) -> PortfolioResponse:
    """Delete an owned holding. Does not delete the underlying instrument."""
    try:
        view = portfolio.delete_holding(principal.user_id, holding_id)
    except _PORTFOLIO_ERRORS as exc:
        _map_portfolio_error(exc)
        raise  # pragma: no cover
    return _portfolio_response(view)
