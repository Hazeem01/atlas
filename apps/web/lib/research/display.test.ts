/**
 * Stage 8 research lens display helpers.
 */

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";

import {
  RESEARCH_FRAMING,
  RESEARCH_HORIZONS,
  horizonDefinition,
  horizonTitle,
  lensStatusLabel,
  uiCopyContainsProhibitedLanguage,
} from "./display";

describe("research lens display", () => {
  it("renders three distinct horizon labels", () => {
    assert.equal(RESEARCH_HORIZONS.length, 3);
    const titles = RESEARCH_HORIZONS.map((h) => h.title);
    assert.deepEqual(titles, ["Short-term", "Medium-term", "Long-term"]);
    assert.notEqual(horizonTitle("SHORT"), horizonTitle("MEDIUM"));
    assert.notEqual(horizonTitle("MEDIUM"), horizonTitle("LONG"));
    assert.match(horizonDefinition("SHORT"), /trading days/i);
    assert.match(horizonDefinition("MEDIUM"), /months/i);
    assert.match(horizonDefinition("LONG"), /years/i);
  });

  it("labels empty, generating, failure, and ready states", () => {
    assert.equal(lensStatusLabel("EMPTY"), "No research yet");
    assert.equal(lensStatusLabel("PENDING"), "Generating…");
    assert.equal(lensStatusLabel("FAILED"), "Unavailable");
    assert.equal(lensStatusLabel("REJECTED"), "Unavailable (validation)");
    assert.equal(lensStatusLabel("READY"), "Sourced research");
  });

  it("research framing has no recommendation/prediction language", () => {
    assert.equal(uiCopyContainsProhibitedLanguage(RESEARCH_FRAMING), false);
    assert.equal(uiCopyContainsProhibitedLanguage("you should buy AAPL"), true);
    assert.equal(uiCopyContainsProhibitedLanguage("target price $200"), true);
    assert.equal(uiCopyContainsProhibitedLanguage("will rise tomorrow"), true);
    assert.equal(
      uiCopyContainsProhibitedLanguage("portfolio holdings overview"),
      false,
    );
  });

  // Stage 12 (AC-4): the guard above is worthless unless the instrument page
  // actually applies it to the API-supplied research body before rendering.
  it("is applied to the rendered research body on the instrument page", () => {
    const page = readFileSync(
      new URL("../../app/instruments/[symbol]/page.tsx", import.meta.url),
      "utf8",
    );
    assert.match(page, /uiCopyContainsProhibitedLanguage/);
    assert.match(page, /uiCopyContainsProhibitedLanguage\(lens\.body\)/);
    // The withheld branch must gate the same value that gets rendered.
    assert.match(page, /readyResearchWithheldReason/);
  });
});
