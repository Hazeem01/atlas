"""Market-data application/domain errors (typed unavailable states).

Classification matters: a malformed vendor payload is a data fault, not an
outage, and must not be reported as a provider outage. None of these errors may
carry vendor payloads, URLs, credentials or raw vendor error strings — only the
fixed ``safe_message`` defined here reaches a client.
"""

from __future__ import annotations


class QuoteUnavailableError(Exception):
    """Supported instrument has no quote (maps to NO_DATA)."""

    def __init__(self, key: str) -> None:
        self.key = key
        super().__init__(f"Quote unavailable for {key}")


class HistoryUnavailableError(Exception):
    """Supported instrument has no history for the requested range (NO_DATA)."""

    def __init__(self, key: str) -> None:
        self.key = key
        super().__init__(f"Price history unavailable for {key}")


class MarketDataProviderError(Exception):
    """Base class for provider-side faults.

    ``safe_message`` is deliberately a fixed, provider-neutral string. Subclasses
    must never accept vendor-supplied text.
    """

    safe_message = "Market data provider error."

    def __init__(self, message: str | None = None) -> None:
        self.safe_message = message or type(self).safe_message
        super().__init__(self.safe_message)


class ProviderUnavailableError(MarketDataProviderError):
    """Provider is down, refusing requests or rate-limited (PROVIDER_UNAVAILABLE).

    Never expose provider credentials or raw vendor error strings to clients.
    """

    safe_message = "Market data provider unavailable."


class ProviderTimeoutError(ProviderUnavailableError):
    """Timeout or network failure reaching the provider.

    A subclass of ProviderUnavailableError so existing callers and the 503
    mapping keep working, while logs and metrics can distinguish the cause.
    """

    safe_message = "Market data provider did not respond in time."


class MalformedProviderResponseError(MarketDataProviderError):
    """Provider responded, but the payload could not be normalised.

    This is a data-integrity fault, not an outage. Atlas must not fabricate a
    price to cover it, and must not report the provider as down.
    """

    safe_message = "Market data provider returned an unusable response."


class InstrumentNotSupportedByProviderError(MarketDataProviderError):
    """Provider does not cover the requested instrument at all.

    Distinct from "provider covers it but has no datapoint right now"
    (QuoteUnavailableError / HistoryUnavailableError).
    """

    safe_message = "Market data provider does not support this instrument."

    def __init__(self, key: str, message: str | None = None) -> None:
        self.key = key
        super().__init__(message)
