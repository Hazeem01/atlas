/**
 * Stage 10 — honest missing-data / error copy (J9).
 */

import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  instrumentErrorHeadline,
  instrumentErrorSupport,
  searchEmptySupport,
} from "./display";

describe("instrument error display", () => {
  it("maps NOT_IN_UNIVERSE", () => {
    assert.match(
      instrumentErrorHeadline({ code: "NOT_IN_UNIVERSE" }),
      /not in Atlas v0\.1 universe/i,
    );
    assert.match(
      instrumentErrorSupport({ code: "NOT_IN_UNIVERSE" }),
      /not fabricated/i,
    );
  });

  it("maps UNSUPPORTED_INSTRUMENT", () => {
    assert.match(
      instrumentErrorHeadline({ code: "UNSUPPORTED_INSTRUMENT" }),
      /unsupported/i,
    );
  });

  it("maps NO_DATA and PROVIDER_UNAVAILABLE", () => {
    assert.match(
      instrumentErrorHeadline({ code: "NO_DATA" }),
      /market data unavailable/i,
    );
    assert.match(
      instrumentErrorHeadline({ code: "PROVIDER_UNAVAILABLE" }),
      /provider unavailable/i,
    );
  });

  it("maps 404 without inventing a profile", () => {
    assert.match(
      instrumentErrorHeadline({ status: 404 }),
      /instrument not found/i,
    );
    assert.doesNotMatch(searchEmptySupport(), /recommend|predict|buy|sell/i);
  });
});
