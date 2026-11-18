"""Quote freshness policy (v0.1).

Never invent live/real-time labels. Atlas v0.1 consumes 15-minute delayed and
end-of-day data only (D3), so freshness must be judged against the *cadence
the data claims*, not against a single global threshold.

The policy has four deterministic states:

``MISSING``
    No quote at all.
``CURRENT``
    Delayed-but-expected: within the publication window implied by the cadence.
    A 15-minute-delayed quote that is 15 minutes old is **not** stale.
``LAGGING``
    Older than the intraday publication window but still inside the allowance
    for a normal market closure (overnight, weekend, adjacent holiday). Usable
    and honestly labelled; not stale.
``STALE``
    Beyond any expected closure — the data is no longer current delayed/EOD data.

Provider *unavailability* is deliberately not a freshness state: it is an error
condition on the provider port, not a property of a datapoint.

Only ``CURRENT``/``LAGGING`` → ``AVAILABLE`` is exposed on the public API, so
this refinement does not widen the HTTP contract.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal

from atlas.modules.market_data.domain.models import QuoteAvailability, QuoteCadence
from atlas.shared.time import utc_now

FreshnessState = Literal["CURRENT", "LAGGING", "STALE", "MISSING"]

# D3: quotes are published ~15 minutes behind the exchange.
DELAYED_EXPECTED_DELAY = timedelta(minutes=15)
# Tolerance for provider publication jitter on top of the expected delay.
DELAYED_PUBLICATION_TOLERANCE = timedelta(minutes=30)
# An EOD quote describes the previous session, so a full day is expected.
EOD_PUBLICATION_WINDOW = timedelta(hours=24)
# Longest normal market closure Atlas tolerates before calling data stale:
# Friday close through Tuesday open across an adjacent Monday holiday.
MARKET_CLOSURE_ALLOWANCE = timedelta(days=4)


def publication_window(cadence: QuoteCadence) -> timedelta:
    """Age within which a quote of this cadence is expected to be current."""
    if cadence == "EOD":
        return EOD_PUBLICATION_WINDOW
    return DELAYED_EXPECTED_DELAY + DELAYED_PUBLICATION_TOLERANCE


def classify_freshness(
    *,
    cadence: QuoteCadence,
    as_of_age: timedelta | None,
    has_quote: bool,
) -> FreshnessState:
    """Classify a quote's age against the policy for its cadence."""
    if not has_quote or as_of_age is None:
        return "MISSING"
    if as_of_age <= publication_window(cadence):
        return "CURRENT"
    if as_of_age <= MARKET_CLOSURE_ALLOWANCE:
        return "LAGGING"
    return "STALE"


def availability_from_freshness(state: FreshnessState) -> QuoteAvailability:
    """Collapse the internal freshness state onto the public vocabulary."""
    if state == "MISSING":
        return "MISSING"
    if state == "STALE":
        return "STALE"
    return "AVAILABLE"


def classify_availability(
    *,
    as_of_age: timedelta | None,
    has_quote: bool,
    cadence: QuoteCadence = "DELAYED",
) -> QuoteAvailability:
    """Map presence + age + cadence into AVAILABLE / MISSING / STALE."""
    return availability_from_freshness(
        classify_freshness(cadence=cadence, as_of_age=as_of_age, has_quote=has_quote)
    )


def is_delayed_cadence(cadence: QuoteCadence) -> bool:
    """True when the quote is delayed (vs labelled end-of-day)."""
    return cadence == "DELAYED"


def freshness_for_as_of(as_of: datetime, cadence: QuoteCadence = "DELAYED") -> FreshnessState:
    """Compute the freshness state from an aware UTC as_of timestamp."""
    return classify_freshness(cadence=cadence, as_of_age=utc_now() - as_of, has_quote=True)


def availability_for_as_of(
    as_of: datetime,
    cadence: QuoteCadence = "DELAYED",
) -> QuoteAvailability:
    """Compute public availability from an aware UTC as_of timestamp."""
    return availability_from_freshness(freshness_for_as_of(as_of, cadence))
