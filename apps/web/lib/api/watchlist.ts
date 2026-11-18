import { atlasFetch } from "./client";
import type { QuoteSummary } from "./instruments";

export type WatchlistItem = {
  id: string;
  instrument_id: string;
  symbol: string;
  name: string;
  instrument_type: string;
  created_at: string;
  quote: QuoteSummary;
};

export type WatchlistResponse = {
  items: WatchlistItem[];
};

/** Authenticated watchlist for the current session user. */
export function fetchWatchlist(): Promise<WatchlistResponse> {
  return atlasFetch<WatchlistResponse>("/api/v1/watchlist", {
    method: "GET",
    cache: "no-store",
  });
}

/** Add a supported instrument by ticker or instrument id. */
export function addToWatchlist(input: {
  symbol?: string;
  instrument_id?: string;
}): Promise<WatchlistItem> {
  return atlasFetch<WatchlistItem>("/api/v1/watchlist/items", {
    method: "POST",
    body: input,
    cache: "no-store",
  });
}

/** Remove an instrument from the authenticated user's watchlist. */
export function removeFromWatchlist(idOrSymbol: string): Promise<void> {
  const encoded = encodeURIComponent(idOrSymbol);
  return atlasFetch<void>(`/api/v1/watchlist/items/${encoded}`, {
    method: "DELETE",
    cache: "no-store",
  });
}
