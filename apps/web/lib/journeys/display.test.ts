/**
 * Journey-oriented display helpers used by Stage 10 surfaces.
 */

import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { lensStatusLabel } from "../research/display";
import {
  PORTFOLIO_EMPTY_HEADLINE,
  PORTFOLIO_PNL_LABEL,
  formatWeight,
  isMissingPrice,
} from "../portfolio/helpers";
import {
  WATCHLIST_EMPTY_HEADLINE,
  WATCHLIST_MISSING_QUOTE,
} from "../watchlist/helpers";
import {
  NOTES_EMPTY_HEADLINE,
  isBlankNoteBody,
} from "../notes/helpers";

describe("Stage 10 journey display contracts", () => {
  it("auth framing journeys rely on empty workspace copy", () => {
    assert.match(WATCHLIST_EMPTY_HEADLINE, /empty|no instruments/i);
    assert.match(PORTFOLIO_EMPTY_HEADLINE, /empty/i);
    assert.match(NOTES_EMPTY_HEADLINE, /no |empty/i);
  });

  it("portfolio missing-price and weight display stay honest", () => {
    assert.equal(isMissingPrice("MISSING_PRICE"), true);
    assert.equal(formatWeight(null), "—");
    assert.equal(formatWeight("0.25"), "25.00%");
    assert.match(PORTFOLIO_PNL_LABEL, /user-entered average cost/i);
  });

  it("watchlist missing quote is labelled", () => {
    assert.match(WATCHLIST_MISSING_QUOTE, /unavailable|missing|no quote/i);
  });

  it("research statuses cover pending/ready/failed/rejected/empty", () => {
    for (const status of [
      "EMPTY",
      "PENDING",
      "READY",
      "FAILED",
      "REJECTED",
    ] as const) {
      assert.ok(lensStatusLabel(status).length > 0);
    }
  });

  it("blank notes are rejected client-side", () => {
    assert.equal(isBlankNoteBody("   "), true);
    assert.equal(isBlankNoteBody("thesis"), false);
  });
});
