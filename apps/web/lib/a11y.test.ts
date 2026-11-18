/**
 * Stage 12.1 accessibility regression tests (NFR-11 / D-09).
 *
 * These are source-scanning assertions, matching the existing frontend test
 * strategy (see `lib/framing.test.ts`). They are deliberately weaker than
 * rendered-DOM tests: D-15 (no React Testing Library) remains open, and these
 * tests prove the markup is *present in source*, not that a screen reader
 * announces it. They exist so the Stage 12.1 fixes cannot silently regress.
 */

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, it } from "node:test";

const WEB_ROOT = join(import.meta.dirname, "..");

function read(...parts: string[]): string {
  return readFileSync(join(WEB_ROOT, ...parts), "utf8");
}

describe("app shell keyboard bypass", () => {
  const shell = read("components", "AppShell.tsx");

  it("offers a skip link before the header", () => {
    assert.match(shell, /Skip to main content/);
    const skipAt = shell.indexOf("Skip to main content");
    const headerAt = shell.indexOf("<header");
    assert.ok(skipAt > 0 && skipAt < headerAt, "skip link must precede the header");
  });

  it("targets a main landmark that can receive focus", () => {
    assert.match(shell, /href="#main-content"/);
    assert.match(shell, /id="main-content"/);
    assert.match(shell, /tabIndex=\{-1\}/);
  });

  it("keeps the skip link visible only while focused", () => {
    const css = read("components", "AppShell.module.css");
    assert.match(css, /\.skipLink\s*\{/);
    assert.match(css, /\.skipLink:focus\s*\{/);
  });

  it("still renders the D14 framing banner above the footer", () => {
    const bannerAt = shell.indexOf("{FRAMING_BANNER}");
    const footerAt = shell.indexOf("<footer");
    assert.ok(bannerAt > 0 && bannerAt < footerAt);
  });
});

describe("holdings table is named and reachable", () => {
  const page = read("app", "portfolio", "page.tsx");

  it("gives the table an accessible name via caption", () => {
    assert.match(page, /<caption/);
  });

  it("makes the horizontal scroll container a focusable named region", () => {
    assert.match(page, /role="region"/);
    assert.match(page, /aria-label="Holdings table \(scrollable\)"/);
    assert.match(page, /tabIndex=\{0\}/);
  });

  it("replaces the aria-label-only summary div with a labelled section heading", () => {
    assert.match(page, /aria-labelledby="portfolio-summary-heading"/);
    assert.match(page, /id="portfolio-summary-heading"/);
  });
});

describe("error and status regions are persistent live regions", () => {
  const pages = [
    read("app", "portfolio", "page.tsx"),
    read("app", "watchlist", "page.tsx"),
    read("app", "instruments", "[symbol]", "page.tsx"),
  ];

  it("wraps messages in containers that stay mounted", () => {
    for (const page of pages) {
      assert.match(page, /aria-live="assertive"/);
      assert.match(page, /aria-live="polite"/);
      assert.match(page, /aria-atomic="true"/);
    }
  });
});

describe("focus is not dropped after destructive actions", () => {
  it("moves focus to a status message after delete/remove", () => {
    const portfolio = read("app", "portfolio", "page.tsx");
    const watchlist = read("app", "watchlist", "page.tsx");
    const instrument = read("app", "instruments", "[symbol]", "page.tsx");

    assert.match(portfolio, /activityRef\.current\?\.focus\(\)/);
    assert.match(portfolio, /Removed \$\{symbol\} from your holdings\./);

    assert.match(watchlist, /activityRef\.current\?\.focus\(\)/);
    assert.match(watchlist, /Removed \$\{item\.symbol\} from your watchlist\./);

    assert.match(instrument, /notesActivityRef\.current\?\.focus\(\)/);
    assert.match(instrument, /Note deleted\./);
  });
});

describe("watchlist heading structure", () => {
  it("gives the populated list a heading, not just an empty-state one", () => {
    const page = read("app", "watchlist", "page.tsx");
    assert.match(page, /Followed instruments/);
  });
});

describe("chart has a non-visual equivalent", () => {
  const chart = read("components", "PriceHistoryChart.tsx");

  it("offers the close prices as a table", () => {
    assert.match(chart, /View close prices as a table/);
    assert.match(chart, /<table/);
    assert.match(chart, /scope="col"/);
    assert.match(chart, /<caption/);
  });

  it("keeps the SVG labelled for assistive technology", () => {
    assert.match(chart, /role="img"/);
    assert.match(chart, /aria-label=/);
  });
});

describe("route boundaries degrade honestly", () => {
  it("has a not-found boundary inside the app shell", () => {
    const page = read("app", "not-found.tsx");
    assert.match(page, /AppShell/);
    assert.match(page, /Page not found/);
  });

  it("has an error boundary that does not leak the underlying error", () => {
    const page = read("app", "error.tsx");
    assert.match(page, /AppShell/);
    assert.match(page, /role="alert"/);
    // The raw error object must never be rendered.
    assert.doesNotMatch(page, /\{error\.message\}/);
    assert.doesNotMatch(page, /\{error\.stack\}/);
  });
});
