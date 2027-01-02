import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";

// The browser tests run from a list of files (playwright.config.js): one left off it never runs, and nothing says so.
test("every browser test file is on the list that runs", () => {
  const root = new URL("../", import.meta.url);
  const config = readFileSync(new URL("playwright.config.js", root), "utf8");
  const listed = new Set([...config.matchAll(/"([\w-]+\.spec\.js)"/g)].map((m) => m[1]));
  const files = readdirSync(new URL("smoke/", root)).filter((f) => f.endsWith(".spec.js"));
  assert.deepEqual(files.filter((f) => !listed.has(f)), [], "add each to testMatch");
  assert.deepEqual([...listed].filter((f) => !files.includes(f)), [], "listed, but there's no such file");
});
