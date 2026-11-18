/**
 * Stage 4 frontend display helpers — freshness, type labels, missing states.
 * Run: npx --yes tsx --test lib/instruments/display.test.ts
 * (or via npm run test:unit once configured)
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
  nonProductionDataNotice,
  quoteAvailabilityLabel,
} from "./display";

describe("non-production data labelling", () => {
  it("labels a non-production provider using the server-supplied notice", () => {
    assert.equal(
      nonProductionDataNotice({
        is_production: false,
        non_production_notice: "Fixture data — not production market data.",
      }),
      "Fixture data — not production market data.",
    );
  });

  it("falls back to generic copy when the notice is absent or blank", () => {
    for (const notice of [null, "   "]) {
      const result = nonProductionDataNotice({
        is_production: false,
        non_production_notice: notice,
      });
      assert.match(String(result), /not production market data/i);
    }
  });

  it("never warns for a production provider", () => {
    assert.equal(
      nonProductionDataNotice({
        is_production: true,
        non_production_notice: null,
      }),
      null,
    );
    // A production provider must not inherit a stale non-production notice.
    assert.equal(
      nonProductionDataNotice({
        is_production: true,
        non_production_notice: "Fixture data — not production market data.",
      }),
      null,
    );
  });

  it("warns nothing when provider metadata is unavailable", () => {
    assert.equal(nonProductionDataNotice(null), null);
    assert.equal(nonProductionDataNotice(undefined), null);
  });
});

describe("instrument search/detail display", () => {
  it("distinguishes EQUITY and ETF labels", () => {
    assert.equal(instrumentTypeLabel("EQUITY"), "Equity");
    assert.equal(instrumentTypeLabel("ETF"), "ETF");
    assert.notEqual(instrumentTypeLabel("EQUITY"), instrumentTypeLabel("ETF"));
  });

  it("renders missing-data state", () => {
    assert.equal(isMissingQuote("MISSING"), true);
    assert.equal(quoteAvailabilityLabel("MISSING"), "Quote unavailable");
    assert.match(
      freshnessSummary({
        availability: "MISSING",
        cadence: null,
        as_of: null,
        stale: false,
      }),
      /no quote/i,
    );
  });

  it("renders as-of and freshness without live/real-time claims", () => {
    const summary = freshnessSummary({
      availability: "AVAILABLE",
      cadence: "DELAYED",
      as_of: "2026-08-27T15:00:00.000Z",
      stale: false,
    });
    assert.match(summary, /Delayed/i);
    assert.match(summary, /2026-08-27/);
    assert.doesNotMatch(summary, /live/i);
    assert.doesNotMatch(summary, /real-?time/i);
    assert.equal(cadenceLabel("LIVE"), "Delayed");
    assert.equal(formatUsdPrice("190.25"), "$190.25");
    assert.equal(formatAsOf(null), "—");
  });

  it("labels stale quotes explicitly", () => {
    const summary = freshnessSummary({
      availability: "STALE",
      cadence: "EOD",
      as_of: "2026-01-01T21:00:00.000Z",
      stale: true,
    });
    assert.match(summary, /stale/i);
    assert.match(summary, /End of day/i);
  });
});
