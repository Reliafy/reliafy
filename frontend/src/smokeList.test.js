// playwright.config.js names the browser tests to run one by one. A spec file left off that list
// never runs and nothing says so, so every file in smoke/ has to be on it.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";

const config = readFileSync(new URL("../playwright.config.js", import.meta.url), "utf8");
const listed = new Set([...config.matchAll(/"([\w.-]+\.spec\.js)"/g)].map((m) => m[1]));
const files = readdirSync(new URL("../smoke/", import.meta.url)).filter((f) => f.endsWith(".spec.js"));

test("every browser test is on playwright.config.js's list, so it runs", () => {
  assert.ok(files.length > 20, "smoke/ was read");
  assert.deepEqual(files.filter((f) => !listed.has(f)), [], "add these to testMatch in playwright.config.js");
});

test("every browser test on the list is a file that's there", () => {
  assert.deepEqual([...listed].filter((f) => !files.includes(f)), []);
});
