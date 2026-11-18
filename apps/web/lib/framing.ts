/**
 * Consistent Atlas product framing.
 *
 * D14 (closed 2026-08-28, option A): Atlas v0.1 is an informational research
 * tool, not investment advice. D3 (closed 2026-08-28, option B): market data is
 * delayed and must never be presented as live/real-time; no vendor is selected.
 * See `docs/decisions/PRODUCT-OWNER-DECISIONS.md`.
 *
 * Keep copy unobtrusive — not a giant disclaimer on every block — but per
 * PRD AC-3 it must be visible in the app shell itself, not footer-only.
 */

export const FRAMING_SHORT =
  "Atlas is an informational research tool. It is not investment advice and does not claim certainty about future market movements.";

export const FRAMING_WITH_DATA =
  "Atlas is an informational research tool. It is not investment advice and does not claim certainty about future market movements. Market data is delayed or end-of-day and is never live or real-time. Non-production data sources are labelled where they are shown.";

export const FRAMING_AUTH =
  "Atlas is an informational research tool. It is not investment advice and does not claim certainty about future market movements.";

/**
 * AC-3: shown at the top of every authenticated screen so the framing is seen
 * without hunting through a footer. Deliberately one line.
 */
export const FRAMING_BANNER =
  "Informational research tool, not investment advice, and no certainty about future market movements.";

/**
 * The non-production market-data warning is no longer a hard-coded frontend
 * constant. It is driven by provider source/capability metadata returned by the
 * API and rendered via `nonProductionDataNotice` in `lib/instruments/display.ts`,
 * so a production provider cannot inherit a fixture warning and rollback to the
 * fixture provider automatically restores the warning.
 */
