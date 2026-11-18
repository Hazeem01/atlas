/**
 * Private ticker notes UI helpers.
 * Notes are user-authored records — not recommendations, signals, or AI analysis.
 */

export const NOTES_SECTION_TITLE = "Private notes";

export const NOTES_SECTION_INTRO =
  "These notes are private to your account. Atlas does not interpret, score, or turn them into recommendations.";

export const NOTES_EMPTY_HEADLINE = "No notes yet.";

export const NOTES_EMPTY_SUPPORT =
  "Add a private note about this instrument. Notes store your own thinking only.";

export const NOTES_DELETE_CONFIRM =
  "Delete this private note? This cannot be undone.";

/** Maximum note body length (must match backend MAX_NOTE_BODY_LENGTH). */
export const MAX_NOTE_BODY_LENGTH = 8_000;

/**
 * Format a server ISO timestamp for display.
 * Returns an empty string when the value is missing/invalid — never fabricates times.
 */
export function formatNoteTimestamp(iso: string | null | undefined): string {
  if (!iso) return "";
  const parsed = Date.parse(iso);
  if (Number.isNaN(parsed)) return "";
  return new Date(parsed).toISOString().replace("T", " ").replace(/\.\d{3}Z$/, " UTC");
}

/** True when the draft is empty or whitespace-only (client-side hint only). */
export function isBlankNoteBody(body: string): boolean {
  return body.trim().length === 0;
}

/** True when trimmed body exceeds the application maximum. */
export function isNoteBodyTooLong(body: string): boolean {
  return body.trim().length > MAX_NOTE_BODY_LENGTH;
}
