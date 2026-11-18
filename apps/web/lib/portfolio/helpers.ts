/**
 * Portfolio UI formatting helpers.
 * Display only — portfolio maths are computed on the server (FR-15, NFR-16).
 */

export const PORTFOLIO_EMPTY_HEADLINE = "Your portfolio is empty";

export const PORTFOLIO_EMPTY_SUPPORT =
  "This is a manually maintained long-only USD portfolio. Add a supported equity or ETF with a positive quantity. Optional average cost and acquired-on date can be recorded for your own reference.";

export const PORTFOLIO_FRAMING =
  "Manually maintained portfolio — not a managed account, brokerage account, or trading product.";

export const PORTFOLIO_PNL_LABEL =
  "Unrealised P&L vs user-entered average cost";

/**
 * FR-18: v0.1 does not apply corporate actions automatically, so the user must
 * be told that maintaining quantities after splits and similar events is their
 * responsibility.
 */
export const PORTFOLIO_CORPORATE_ACTIONS_NOTE =
  "Atlas does not apply corporate actions automatically. After a stock split, spin-off, or similar event you are responsible for updating your quantities and average cost yourself.";

export const PORTFOLIO_MISSING_PRICE = "Price unavailable";

export function formatQuantity(value: string | null | undefined): string {
  if (value == null || value === "") {
    return "—";
  }
  const num = Number(value);
  if (Number.isNaN(num)) {
    return value;
  }
  return new Intl.NumberFormat("en-US", {
    maximumFractionDigits: 8,
  }).format(num);
}

export function formatWeight(value: string | null | undefined): string {
  if (value == null || value === "") {
    return "—";
  }
  const num = Number(value);
  if (Number.isNaN(num)) {
    return value;
  }
  return `${(num * 100).toFixed(2)}%`;
}

export function formatPnl(value: string | null | undefined): string {
  if (value == null || value === "") {
    return "—";
  }
  const num = Number(value);
  if (Number.isNaN(num)) {
    return value;
  }
  const formatted = new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    signDisplay: "exceptZero",
  }).format(num);
  return formatted;
}

export function formatConcentration(
  largestWeight: string | null | undefined,
): string {
  if (largestWeight == null || largestWeight === "") {
    return "—";
  }
  return formatWeight(largestWeight);
}

export function pricingStatusLabel(
  status: string,
  reason: string | null | undefined,
): string {
  if (status === "PRICED") {
    return "Priced";
  }
  if (reason === "PROVIDER_UNAVAILABLE") {
    return "Quote provider unavailable";
  }
  return PORTFOLIO_MISSING_PRICE;
}

export function isMissingPrice(status: string): boolean {
  return status === "MISSING_PRICE";
}
