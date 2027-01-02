// Run with: node --test src/
// index.css is the one place that orders the shared stylesheet: it holds only
// @imports, and every file in styles/ is on its list once. A rule appended to
// index.css would dodge the per-file guards (and the order the files rely on),
// and a file left off the list would never load.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { readStyles, styleFiles } from "./chain.js";

const index = readFileSync(new URL("../index.css", import.meta.url), "utf8");

test("index.css holds only its list of imports", () => {
  const left = index.replace(/\/\*[\s\S]*?\*\//g, "").split("\n").map((l) => l.trim()).filter(Boolean)
    .filter((l) => !/^@import "\.\/(tokens|utilities|table|text|styles\/[\w-]+)\.css";$/.test(l));
  assert.deepEqual(left, [], "a rule goes in the file under styles/ that owns its subject, never in index.css");
});

test("every file in styles/ is imported once, after the four shared sheets", () => {
  const listed = styleFiles();
  const onDisk = readdirSync(fileURLToPath(new URL(".", import.meta.url))).filter((f) => f.endsWith(".css")).sort();
  assert.deepEqual([...listed].sort(), onDisk);
  assert.equal(new Set(listed).size, listed.length, "a file is imported once");
  const imports = [...index.matchAll(/^@import "\.\/([\w/-]+\.css)";$/gm)].map((m) => m[1]);
  assert.deepEqual(imports.slice(0, 4), ["tokens.css", "utilities.css", "table.css", "text.css"]);
  assert.ok(imports.slice(4).every((f) => f.startsWith("styles/")));
});

test("the phone layout stays after everything it overrides", () => {
  // styles/phone.css opens "Last in the file so they win"; only the later additions follow it.
  const listed = styleFiles();
  assert.deepEqual(listed.slice(listed.indexOf("phone.css")), ["phone.css", "late.css"]);
  assert.ok(readStyles().length > 0);
});
