/**
 * Watchlist UI copy and membership helpers.
 * No recommendation language; no fabricated instruments or prices.
 */

export const WATCHLIST_EMPTY_HEADLINE = "Your watchlist is empty";

export const WATCHLIST_EMPTY_SUPPORT =
  "Search for a supported equity or ETF, open its page, and add it to your watchlist. The list is private to your account and persists across sessions.";

export const WATCHLIST_MISSING_QUOTE = "Quote unavailable";

export function isOnWatchlist(
  items: ReadonlyArray<{ symbol: string; instrument_id: string }>,
  instrument: { symbol: string; id: string },
): boolean {
  const symbol = instrument.symbol.toUpperCase();
  return items.some(
    (item) =>
      item.instrument_id === instrument.id ||
      item.symbol.toUpperCase() === symbol,
  );
}
