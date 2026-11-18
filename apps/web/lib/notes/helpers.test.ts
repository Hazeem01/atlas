/**
 * Stage 9 notes frontend helpers — empty state, timestamps, validation hints.
 * Run: npm run test:unit
 */

import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  MAX_NOTE_BODY_LENGTH,
  NOTES_DELETE_CONFIRM,
  NOTES_EMPTY_HEADLINE,
  NOTES_EMPTY_SUPPORT,
  NOTES_SECTION_INTRO,
  NOTES_SECTION_TITLE,
  formatNoteTimestamp,
  isBlankNoteBody,
  isNoteBodyTooLong,
} from "./helpers";

describe("notes empty state", () => {
  it("provides a private-notes empty state without AI/recommendation language", () => {
    assert.equal(NOTES_EMPTY_HEADLINE, "No notes yet.");
    assert.match(NOTES_SECTION_TITLE, /private notes/i);
    assert.match(NOTES_EMPTY_SUPPORT, /private note/i);
    assert.match(NOTES_SECTION_INTRO, /does not interpret/i);
    assert.match(NOTES_SECTION_INTRO, /does not.*recommendations/i);
    // Affirmative advice verbs must not appear as product promises.
    assert.doesNotMatch(NOTES_SECTION_INTRO, /\b(buy|sell|predict|signal)\b/i);
    assert.doesNotMatch(NOTES_EMPTY_SUPPORT, /recommend|thesis score|AI analysis/i);
  });
});

describe("notes timestamps", () => {
  it("formats server ISO timestamps without fabricating missing values", () => {
    assert.equal(formatNoteTimestamp(null), "");
    assert.equal(formatNoteTimestamp(undefined), "");
    assert.equal(formatNoteTimestamp("not-a-date"), "");
    const formatted = formatNoteTimestamp("2026-08-28T12:30:00.000Z");
    assert.match(formatted, /2026-08-28/);
    assert.match(formatted, /12:30:00/);
    assert.match(formatted, /UTC/);
  });
});

describe("notes body helpers", () => {
  it("detects blank and over-long drafts", () => {
    assert.equal(isBlankNoteBody(""), true);
    assert.equal(isBlankNoteBody("   "), true);
    assert.equal(isBlankNoteBody("holding thesis"), false);
    assert.equal(isNoteBodyTooLong("short"), false);
    assert.equal(isNoteBodyTooLong("x".repeat(MAX_NOTE_BODY_LENGTH)), false);
    assert.equal(isNoteBodyTooLong("x".repeat(MAX_NOTE_BODY_LENGTH + 1)), true);
  });

  it("keeps delete confirmation copy plain and non-advisory", () => {
    assert.match(NOTES_DELETE_CONFIRM, /delete/i);
    assert.doesNotMatch(NOTES_DELETE_CONFIRM, /recommend|predict/i);
  });
});
