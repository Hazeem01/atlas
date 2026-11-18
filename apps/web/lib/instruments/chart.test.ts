/**
 * Stage 10 — SVG chart helpers (display only).
 */

import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  chartPath,
  chartRangeLabel,
  toChartPoints,
} from "./chart";

describe("price history chart helpers", () => {
  it("skips non-numeric closes", () => {
    const points = toChartPoints([
      {
        session_date: "2026-01-02",
        close: "100",
        open: null,
        high: null,
        low: null,
        volume: null,
      },
      {
        session_date: "2026-01-03",
        close: "not-a-number",
        open: null,
        high: null,
        low: null,
        volume: null,
      },
      {
        session_date: "2026-01-04",
        close: "110",
        open: null,
        high: null,
        low: null,
        volume: null,
      },
    ]);
    assert.equal(points.length, 2);
    assert.equal(points[0]!.close, 100);
    assert.equal(points[1]!.close, 110);
  });

  it("builds an SVG path for multiple points", () => {
    const path = chartPath(
      [
        { session_date: "2026-01-02", close: 100 },
        { session_date: "2026-01-03", close: 110 },
      ],
      100,
      50,
      0,
    );
    assert.match(path, /^M/);
    assert.match(path, / L/);
  });

  it("labels empty and ranged history", () => {
    assert.equal(chartRangeLabel([]), "No history");
    assert.equal(
      chartRangeLabel([
        { session_date: "2026-01-02", close: 1 },
        { session_date: "2026-01-10", close: 2 },
      ]),
      "2026-01-02 → 2026-01-10",
    );
  });
});
