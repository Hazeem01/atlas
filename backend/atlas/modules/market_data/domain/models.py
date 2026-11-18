"""Provider-independent market-data value objects.

Adapters map vendor payloads into these types. Provider-specific response
objects must not leak into domain/application code.

Freshness vocabulary (v0.1): DELAYED, EOD, STALE, MISSING.
Never label data as "live" or "real-time" unless a future provider contract
(D3) explicitly supports that claim.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Final, Literal
from uuid import UUID

from atlas.shared.currency import USD

QuoteCadence = Literal["DELAYED", "EOD"]
QuoteAvailability = Literal["AVAILABLE", "MISSING", "STALE"]
AdjustmentPolicy = Literal["SPLIT_ADJUSTED", "UNADJUSTED"]

# Outcome of resolving one instrument's quote. Distinguishes "provider has no
# datapoint" from "provider could not be reached" so callers never conflate them.
QuoteLookupOutcome = Literal["RESOLVED", "MISSING", "PROVIDER_UNAVAILABLE"]

FIXTURE_PROVIDER_SOURCE: Final = "fixture-dev"
DEFAULT_ADJUSTMENT_POLICY: Final[AdjustmentPolicy] = "SPLIT_ADJUSTED"

# Displayed whenever the selected provider declares itself non-production.
# Deliberately names no vendor: a production adapter simply stops emitting it.
#
# The wording deliberately avoids the words this codebase forbids in API
# responses ("live", "real-time"): cadence labelling already carries that
# meaning, and API responses are asserted to contain neither.
NON_PRODUCTION_MARKET_DATA_NOTICE: Final = (
    "Non-production market-data source — development and test data only, not "
    "production market data. Prices are delayed or end-of-day."
)


@dataclass(frozen=True, slots=True)
class ProviderInstrumentRef:
    """Thin vendor-facing instrument hint (adapter boundary only)."""

    vendor_symbol: str
    name: str
    instrument_type: str
    exchange: str | None = None
    currency: str = USD


@dataclass(frozen=True, slots=True)
class ProviderQuote:
    """Normalised quote returned by a MarketDataProvider adapter.

    Not a vendor SDK object — adapters must map into this shape before leaving
    the infrastructure layer.
    """

    vendor_symbol: str
    price: Decimal
    currency: str
    as_of: datetime
    cadence: QuoteCadence
    source: str
    provider_native_as_of: datetime | None = None
    metadata: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class ProviderBar:
    """Normalised historical session bar from a MarketDataProvider adapter."""

    vendor_symbol: str
    session_date: date
    close: Decimal
    currency: str
    adjustment_policy: AdjustmentPolicy
    source: str
    open: Decimal | None = None
    high: Decimal | None = None
    low: Decimal | None = None
    volume: Decimal | None = None
    as_of: datetime | None = None


@dataclass(frozen=True, slots=True)
class ProviderHealth:
    """Provider readiness and capability metadata (never credentials).

    ``is_production`` is the adapter's own declaration of whether it serves
    production market data. It drives the non-production warning in the UI, so a
    real adapter cannot inherit fixture warnings and a fixture adapter cannot
    hide behind a production label.
    """

    healthy: bool
    source: str
    detail: str
    is_production: bool = False


@dataclass(frozen=True, slots=True)
class MarketDataProviderInfo:
    """Provider descriptor exposed to callers/UI. Contains no credentials."""

    source: str
    healthy: bool
    is_production: bool
    non_production_notice: str | None


@dataclass(frozen=True, slots=True)
class Quote:
    """Application quote bound to canonical instrument identity."""

    instrument_id: UUID
    symbol: str
    price: Decimal
    currency: str
    as_of: datetime
    observed_at: datetime
    source: str
    is_delayed: bool
    cadence: QuoteCadence
    availability: QuoteAvailability
    provider_native_as_of: datetime | None = None
    # Provenance carried from the adapter. Not currently persisted — durable
    # storage requires the documented migration in
    # docs/engineering/STAGE-13-PREIMPLEMENTATION-REMEDIATION.md.
    provider_metadata: Mapping[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class QuoteLookup:
    """Result of resolving one instrument's quote in a batch operation."""

    instrument_id: UUID
    symbol: str
    outcome: QuoteLookupOutcome
    quote: Quote | None = None


@dataclass(frozen=True, slots=True)
class HistoryPoint:
    """One session in a labelled historical series."""

    session_date: date
    close: Decimal
    open: Decimal | None = None
    high: Decimal | None = None
    low: Decimal | None = None
    volume: Decimal | None = None


@dataclass(frozen=True, slots=True)
class PriceHistory:
    """Historical series with explicit adjustment labelling (FR-10)."""

    instrument_id: UUID
    symbol: str
    currency: str
    adjustment_policy: AdjustmentPolicy
    source: str
    range_start: date
    range_end: date
    points: tuple[HistoryPoint, ...]
