/**
 * Stage 5 watchlist frontend helpers — empty state, membership, missing quotes.
 * Run: npm run test:unit
 */

import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  cadenceLabel,
  formatAsOf,
  formatUsdPrice,
  freshnessSummary,
  instrumentTypeLabel,
  isMissingQuote,
  quoteAvailabilityLabel,
} from "../instruments/display";
import {
  WATCHLIST_EMPTY_HEADLINE,
  WATCHLIST_EMPTY_SUPPORT,
  WATCHLIST_MISSING_QUOTE,
  isOnWatchlist,
} from "./helpers";

describe("watchlist empty state", () => {
  it("provides a useful empty state without fabricating suggestions", () => {
    assert.match(WATCHLIST_EMPTY_HEADLINE, /empty/i);
    assert.match(WATCHLIST_EMPTY_SUPPORT, /search/i);
    assert.doesNotMatch(WATCHLIST_EMPTY_SUPPORT, /recommend|buy|sell|hold|predict/i);
    assert.doesNotMatch(WATCHLIST_EMPTY_SUPPORT, /AAPL|SPY|suggested/i);
  });
});

describe("watchlist membership", () => {
  it("detects add/remove membership by id or symbol", () => {
    const items = [
      { symbol: "AAPL", instrument_id: "id-1" },
      { symbol: "SPY", instrument_id: "id-2" },
    ];
    assert.equal(isOnWatchlist(items, { symbol: "AAPL", id: "id-1" }), true);
    assert.equal(isOnWatchlist(items, { symbol: "msft", id: "id-9" }), false);
    assert.equal(isOnWatchlist([], { symbol: "AAPL", id: "id-1" }), false);
  });
});

describe("watchlist quote rendering", () => {
  it("renders missing and stale quote states for list rows", () => {
    assert.equal(WATCHLIST_MISSING_QUOTE, quoteAvailabilityLabel("MISSING"));
    assert.equal(isMissingQuote("MISSING"), true);
    assert.equal(formatUsdPrice(null), "—");
    assert.equal(instrumentTypeLabel("ETF"), "ETF");

    const missing = freshnessSummary({
      availability: "MISSING",
      cadence: null,
      as_of: null,
      stale: false,
    });
    assert.match(missing, /no quote/i);

    const stale = freshnessSummary({
      availability: "STALE",
      cadence: "EOD",
      as_of: "2026-01-01T21:00:00.000Z",
      stale: true,
    });
    assert.match(stale, /stale/i);
    assert.match(stale, /End of day/i);
    assert.equal(cadenceLabel("DELAYED"), "Delayed");
    assert.equal(formatAsOf("2026-08-27T15:00:00.000Z").includes("2026-08-27"), true);
  });
});
