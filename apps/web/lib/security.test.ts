/**
 * Stage 11 — frontend security sanity checks.
 *
 * Notes must render as text (no HTML injection helpers).
 * Client bundles must not embed auth/vendor secrets.
 */

import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

const root = join(fileURLToPath(new URL(".", import.meta.url)), "..");

function walk(dir: string, acc: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    if (name === "node_modules" || name === ".next") continue;
    const path = join(dir, name);
    const st = statSync(path);
    if (st.isDirectory()) walk(path, acc);
    else if (/\.(ts|tsx|js|jsx|mjs)$/.test(name)) acc.push(path);
  }
  return acc;
}

describe("Stage 11 frontend security", () => {
  it("does not use dangerouslySetInnerHTML anywhere in app source", () => {
    const files = walk(root);
    for (const file of files) {
      if (file.includes(".test.")) continue;
      const text = readFileSync(file, "utf8");
      assert.equal(
        text.includes("dangerouslySetInnerHTML"),
        false,
        `${file} must not use dangerouslySetInnerHTML`,
      );
    }
  });

  it("does not embed secret-like env keys in client source", () => {
    const forbidden = [
      "SESSION_SECRET",
      "LLM_API_KEY",
      "MARKET_DATA_API_KEY",
      "DATABASE_URL",
      "password_hash",
      "atlas_session=",
    ];
    const files = walk(join(root, "app"))
      .concat(walk(join(root, "components")), walk(join(root, "lib")))
      .filter((file) => !file.includes(".test."));
    for (const file of files) {
      const text = readFileSync(file, "utf8");
      for (const marker of forbidden) {
        assert.equal(
          text.includes(marker),
          false,
          `${file} must not reference ${marker}`,
        );
      }
    }
  });

  it("renders note bodies as React text children (instrument page)", () => {
    const page = readFileSync(
      join(root, "app/instruments/[symbol]/page.tsx"),
      "utf8",
    );
    assert.match(page, /\{note\.body\}/);
    assert.equal(page.includes("dangerouslySetInnerHTML"), false);
  });

  it("keeps API credentials cookie-based (credentials include)", () => {
    const client = readFileSync(join(root, "lib/api/client.ts"), "utf8");
    assert.match(client, /credentials:\s*credentials\s*\?\?\s*"include"/);
    assert.equal(client.includes("localStorage"), false);
    assert.equal(client.includes("sessionStorage"), false);
  });
});
