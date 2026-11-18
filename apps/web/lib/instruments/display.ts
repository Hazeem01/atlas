/**
 * Display helpers for instrument / market-data UI.
 * Deterministic labels only — never invent prices or claim live/real-time.
 */

export function instrumentTypeLabel(instrumentType: string): string {
  switch (instrumentType) {
    case "EQUITY":
      return "Equity";
    case "ETF":
      return "ETF";
    default:
      return instrumentType;
  }
}

export function quoteAvailabilityLabel(availability: string): string {
  switch (availability) {
    case "AVAILABLE":
      return "Available";
    case "MISSING":
      return "Quote unavailable";
    case "STALE":
      return "Stale";
    default:
      return availability;
  }
}

export function cadenceLabel(cadence: string | null | undefined): string {
  if (!cadence) {
    return "Unknown cadence";
  }
  switch (cadence) {
    case "DELAYED":
      return "Delayed";
    case "EOD":
      return "End of day";
    case "LIVE":
    case "REAL_TIME":
    case "REALTIME":
      // Never present fixture/vendor data as live unless D3 closes that claim.
      return "Delayed";
    default:
      return cadence;
  }
}

export function formatAsOf(iso: string | null | undefined): string {
  if (!iso) {
    return "—";
  }
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) {
    return iso;
  }
  return parsed.toISOString().replace("T", " ").replace(/\.\d{3}Z$/, " UTC");
}

export function formatUsdPrice(value: string | null | undefined): string {
  if (value == null || value === "") {
    return "—";
  }
  const num = Number(value);
  if (Number.isNaN(num)) {
    return value;
  }
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
  }).format(num);
}

export function isMissingQuote(availability: string): boolean {
  return availability === "MISSING";
}

/**
 * Non-production data warning, driven entirely by provider metadata.
 *
 * Returns null for a production provider, so a future real provider cannot
 * inherit a fixture warning, and no provider name is hard-coded in the UI.
 * Falls back to generic copy only when the API marks the provider
 * non-production without supplying a notice.
 */
export function nonProductionDataNotice(
  provider:
    | {
        is_production: boolean;
        non_production_notice: string | null;
      }
    | null
    | undefined,
): string | null {
  if (!provider || provider.is_production) {
    return null;
  }
  const notice = provider.non_production_notice?.trim();
  return notice
    ? notice
    : "Non-production market-data source — not production market data.";
}

export function freshnessSummary(quote: {
  availability: string;
  cadence: string | null;
  as_of: string | null;
  stale: boolean;
}): string {
  if (isMissingQuote(quote.availability)) {
    return "No quote is available for this instrument.";
  }
  const parts = [
    quoteAvailabilityLabel(quote.availability),
    cadenceLabel(quote.cadence),
    `as of ${formatAsOf(quote.as_of)}`,
  ];
  if (quote.stale || quote.availability === "STALE") {
    parts.push("(stale — not current delayed/EOD data)");
  }
  return parts.join(" · ");
}
