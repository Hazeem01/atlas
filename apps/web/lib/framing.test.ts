/**
 * Stage 10 — framing and product-language guards.
 */

import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, it } from "node:test";

import {
  FRAMING_AUTH,
  FRAMING_BANNER,
  FRAMING_SHORT,
  FRAMING_WITH_DATA,
} from "./framing";
import { nonProductionDataNotice } from "./instruments/display";
import { uiCopyContainsProhibitedLanguage } from "./research/display";
import {
  PORTFOLIO_FRAMING,
  PORTFOLIO_PNL_LABEL,
} from "./portfolio/helpers";
import { RESEARCH_FRAMING } from "./research/display";

function walkFiles(dir: string, acc: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    if (name === "node_modules" || name === ".next") continue;
    const full = join(dir, name);
    const st = statSync(full);
    if (st.isDirectory()) {
      walkFiles(full, acc);
    } else if (/\.(tsx|ts|css)$/.test(name) && !name.endsWith(".test.ts")) {
      acc.push(full);
    }
  }
  return acc;
}

describe("product framing", () => {
  it("states informational / not advice / no certainty", () => {
    for (const copy of [FRAMING_SHORT, FRAMING_AUTH, FRAMING_WITH_DATA]) {
      assert.match(copy, /informational/i);
      assert.match(copy, /not investment advice/i);
      assert.match(copy, /does not claim certainty/i);
      assert.equal(uiCopyContainsProhibitedLanguage(copy), false);
    }
  });

  it("D14: frames Atlas as a research tool, never as advice or decision support", () => {
    for (const copy of [
      FRAMING_SHORT,
      FRAMING_AUTH,
      FRAMING_WITH_DATA,
      FRAMING_BANNER,
    ]) {
      assert.match(copy, /research tool|informational/i);
      assert.doesNotMatch(copy, /decision support/i);
      assert.doesNotMatch(copy, /provisional|D14/i);
    }
  });

  it("AC-3: framing banner renders in the app shell, not footer-only", () => {
    const shell = readFileSync(
      join(import.meta.dirname, "..", "components", "AppShell.tsx"),
      "utf8",
    );
    assert.match(shell, /FRAMING_BANNER/);
    // The banner must sit outside the footer element.
    const bannerAt = shell.indexOf("{FRAMING_BANNER}");
    const footerAt = shell.indexOf("<footer");
    assert.ok(bannerAt > 0 && bannerAt < footerAt);
  });

  it("D3: data-bearing framing states delayed, never live", () => {
    assert.match(FRAMING_WITH_DATA, /delayed/i);
    assert.match(FRAMING_WITH_DATA, /never live or real-time/i);
  });

  it("labels non-production market data from provider metadata, not hard-coded copy", () => {
    const notice = nonProductionDataNotice({
      is_production: false,
      non_production_notice:
        "Non-production market-data source — development and test data only, not production market data.",
    });
    assert.ok(notice);
    assert.match(notice, /not production market data/i);
    assert.equal(uiCopyContainsProhibitedLanguage(notice), false);
  });

  it("no frontend source file hard-codes a market-data provider name", () => {
    const root = join(import.meta.dirname, "..");
    for (const file of walkFiles(root)) {
      const text = readFileSync(file, "utf8")
        .replace(/\/\*[\s\S]*?\*\//g, "")
        .replace(/\/\/.*$/gm, "");
      assert.doesNotMatch(text, /fixture-dev/i, file);
    }
  });

  it("labels portfolio P&L vs user-entered average cost", () => {
    assert.equal(
      PORTFOLIO_PNL_LABEL,
      "Unrealised P&L vs user-entered average cost",
    );
    assert.match(PORTFOLIO_FRAMING, /manually maintained/i);
    assert.doesNotMatch(PORTFOLIO_FRAMING, /managed portfolio|optimis/i);
  });

  it("research framing has no recommendation language", () => {
    assert.equal(uiCopyContainsProhibitedLanguage(RESEARCH_FRAMING), false);
  });
});

describe("frontend product-language audit", () => {
  it("UI source files do not introduce recommendation/prediction CTAs", () => {
    const root = join(import.meta.dirname, "..");
    const files = walkFiles(root);
    const banned = [
      /\bAtlas recommends\b/i,
      /\bAtlas predicts\b/i,
      /\btarget price\b/i,
      /\bprice target\b/i,
      /\bentry zone\b/i,
      /\bexit zone\b/i,
      /\bexpected return\b/i,
      /\bbeat the market\b/i,
      /\byou should buy\b/i,
      /\byou should sell\b/i,
    ];
    for (const file of files) {
      const text = readFileSync(file, "utf8");
      // Strip comments that document prohibited language.
      const stripped = text
        .replace(/\/\*[\s\S]*?\*\//g, "")
        .replace(/\/\/.*$/gm, "");
      for (const pattern of banned) {
        assert.equal(
          pattern.test(stripped),
          false,
          `${file} matched ${pattern}`,
        );
      }
    }
  });
});
