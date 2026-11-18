/**
 * Research lens display helpers (Stage 8).
 * Horizons are organisation lenses — not forecasts.
 */

import type { ResearchHorizon, ResearchLensStatus } from "@/lib/api/research";

export type HorizonMeta = {
  code: ResearchHorizon;
  title: string;
  definition: string;
};

export const RESEARCH_HORIZONS: readonly HorizonMeta[] = [
  {
    code: "SHORT",
    title: "Short-term",
    definition: "1–20 trading days",
  },
  {
    code: "MEDIUM",
    title: "Medium-term",
    definition: "1–6 months",
  },
  {
    code: "LONG",
    title: "Long-term",
    definition: "1+ years",
  },
] as const;

export function horizonTitle(code: string): string {
  const found = RESEARCH_HORIZONS.find((h) => h.code === code);
  return found?.title ?? code;
}

export function horizonDefinition(code: string): string {
  const found = RESEARCH_HORIZONS.find((h) => h.code === code);
  return found?.definition ?? "";
}

export function lensStatusLabel(status: ResearchLensStatus | string): string {
  switch (status) {
    case "EMPTY":
      return "No research yet";
    case "PENDING":
      return "Generating…";
    case "READY":
      return "Sourced research";
    case "REJECTED":
      return "Unavailable (validation)";
    case "FAILED":
      return "Unavailable";
    default:
      return status;
  }
}

/** UI copy must not imply recommendations or predictions. */
export const RESEARCH_FRAMING =
  "Research is sourced summarisation only. It is not investment advice " +
  "and does not prescribe entries, exits, or position sizes. Provenance " +
  "explains where text came from — it does not guarantee correctness.";

const PROHIBITED_UI_PATTERNS = [
  /\byou should buy\b/i,
  /\byou should sell\b/i,
  /\bbuy now\b/i,
  /\bsell now\b/i,
  /\btarget price\b/i,
  /\bprice target\b/i,
  /\bwill rise\b/i,
  /\bwill fall\b/i,
  /\bforecast\b/i,
  /\brecommend buying\b/i,
  /\brecommend selling\b/i,
];

export function uiCopyContainsProhibitedLanguage(text: string): boolean {
  // Allow "holdings" / "shareholder" style words via crude allowlist mask.
  const masked = text
    .replace(/\bholdings?\b/gi, "XXXX")
    .replace(/\bholder\b/gi, "XXXX")
    .replace(/\bheld\b/gi, "XXXX");
  return PROHIBITED_UI_PATTERNS.some((pattern) => pattern.test(masked));
}
