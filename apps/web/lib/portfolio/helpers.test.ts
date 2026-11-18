import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";

import {
  PORTFOLIO_CORPORATE_ACTIONS_NOTE,
  PORTFOLIO_EMPTY_HEADLINE,
  PORTFOLIO_EMPTY_SUPPORT,
  PORTFOLIO_FRAMING,
  PORTFOLIO_PNL_LABEL,
  formatConcentration,
  formatPnl,
  formatQuantity,
  formatWeight,
  isMissingPrice,
  pricingStatusLabel,
} from "./helpers";

describe("portfolio helpers", () => {
  it("formats empty-state copy without recommendations", () => {
    assert.equal(PORTFOLIO_EMPTY_HEADLINE, "Your portfolio is empty");
    assert.match(PORTFOLIO_EMPTY_SUPPORT, /manually maintained/i);
    assert.doesNotMatch(PORTFOLIO_EMPTY_SUPPORT, /recommend|predict|buy|sell/i);
    assert.match(PORTFOLIO_FRAMING, /manually maintained/i);
    assert.match(PORTFOLIO_FRAMING, /not a managed account/i);
    assert.match(PORTFOLIO_FRAMING, /brokerage account/i);
    assert.doesNotMatch(PORTFOLIO_FRAMING, /Atlas recommends|Atlas predicts/i);
  });

  // FR-18: v0.1 applies no corporate actions, so the user must be told that
  // maintaining quantities after splits is their responsibility.
  it("tells the user they must maintain quantities after corporate actions", () => {
    assert.match(PORTFOLIO_CORPORATE_ACTIONS_NOTE, /corporate action/i);
    assert.match(PORTFOLIO_CORPORATE_ACTIONS_NOTE, /split/i);
    assert.match(PORTFOLIO_CORPORATE_ACTIONS_NOTE, /you are responsible/i);
    assert.doesNotMatch(PORTFOLIO_CORPORATE_ACTIONS_NOTE, /automatic(ally)? applied/i);

    // The copy must actually be rendered, not merely exported.
    const page = readFileSync(
      new URL("../../app/portfolio/page.tsx", import.meta.url),
      "utf8",
    );
    assert.match(page, /PORTFOLIO_CORPORATE_ACTIONS_NOTE/);
  });

  it("formats quantity", () => {
    assert.equal(formatQuantity("10"), "10");
    assert.equal(formatQuantity("1.5"), "1.5");
    assert.equal(formatQuantity(null), "—");
  });

  it("formats weight as percent", () => {
    assert.equal(formatWeight("0.4"), "40.00%");
    assert.equal(formatWeight("1"), "100.00%");
    assert.equal(formatWeight(null), "—");
  });

  it("formats concentration from largest weight", () => {
    assert.equal(formatConcentration("0.4"), "40.00%");
    assert.equal(formatConcentration(null), "—");
  });

  it("formats P&L with sign and labels it as vs average cost", () => {
    assert.match(PORTFOLIO_PNL_LABEL, /average cost/i);
    assert.doesNotMatch(PORTFOLIO_PNL_LABEL, /TWR|benchmark|audited/i);
    assert.match(formatPnl("100.5"), /\$/);
    assert.equal(formatPnl(null), "—");
  });

  it("surfaces missing price state", () => {
    assert.equal(isMissingPrice("MISSING_PRICE"), true);
    assert.equal(isMissingPrice("PRICED"), false);
    assert.equal(pricingStatusLabel("PRICED", null), "Priced");
    assert.equal(pricingStatusLabel("MISSING_PRICE", null), "Price unavailable");
    assert.equal(
      pricingStatusLabel("MISSING_PRICE", "PROVIDER_UNAVAILABLE"),
      "Quote provider unavailable",
    );
  });
});
