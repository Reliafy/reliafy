import { test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

test("no stylesheet sets every page's paper: a loaded stylesheet stays, so the next page would print on it", () => {
  const src = fileURLToPath(new URL(".", import.meta.url));
  const sheets = readdirSync(src, { recursive: true }).filter((f) => f.endsWith(".css"));
  assert.ok(sheets.length > 20);
  for (const f of sheets) {
    for (const [rule] of readFileSync(join(src, f), "utf8").matchAll(/@page\s*\{[^}]*\}/g)) {
      assert.doesNotMatch(rule, /\bsize\s*:/, `${f}: name the page (@page some-name) and give it to its own element`);
    }
  }
});
