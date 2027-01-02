import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

// Every search box is the shared ListSearch (components/ListSearch.jsx;
// docs/design-system/components/ListSearch.md): never a raw <input type="search">, a
// TextInput type="search", or a hand-made filter box with its own class.
const ROOT = new URL(".", import.meta.url).pathname;

// Left on purpose, each with its reason.
const ALLOWED = {
  "components/ListSearch.jsx": "the shared search box itself",
  "components/GlobalSearch.jsx": "the top bar's search dialog: its own larger box and keyboard model (GlobalSearch.md)",
  "components/Select.jsx": "Select's type-to-filter inside its own popover (Select.md)",
};

// The hand-made boxes that were moved onto ListSearch; none may come back.
const RETIRED_CLASSES = ["tp-filter"];

function* files(dir, re) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) yield* files(p, re);
    else if (re.test(name) && !/\.test\.js$/.test(name)) yield p;
  }
}

test("no raw search inputs: every search box is ListSearch", () => {
  const found = [];
  for (const p of files(ROOT, /\.jsx?$/)) {
    const rel = p.slice(ROOT.length);
    if (ALLOWED[rel]) continue;
    readFileSync(p, "utf8").split("\n").forEach((line, i) => {
      if (/type[=:]\s*\{?\s*["'`]search["'`]/.test(line)) found.push(`${rel}:${i + 1}`);
    });
  }
  assert.deepEqual(found, [], `Use components/ListSearch.jsx instead of type="search":\n${found.join("\n")}`);
});

test("the retired filter-box classes stay gone", () => {
  const found = [];
  for (const p of files(ROOT, /\.(jsx?|css)$/)) {
    const rel = p.slice(ROOT.length);
    const src = readFileSync(p, "utf8");
    for (const c of RETIRED_CLASSES) if (new RegExp(`\\b${c}\\b`).test(src)) found.push(`${rel}: ${c}`);
  }
  assert.deepEqual(found, [], `Use ListSearch (className for layout only):\n${found.join("\n")}`);
});

test("ListSearch's styles stay on the box, not on a parent's input", () => {
  // A parent rule that styles the input inside a list search (padding, borders, font) fights the
  // shared box; parents set only where the box sits.
  const found = [];
  for (const p of files(ROOT, /\.css$/)) {
    const rel = p.slice(ROOT.length);
    if (rel === "components/ListSearch.css" || rel === "styles/workspace.css") continue;
    readFileSync(p, "utf8").split("\n").forEach((line, i) => {
      if (/\.(list-search|search)\b[^{]*\binput\b/.test(line) && !/gsearch-box/.test(line)) found.push(`${rel}:${i + 1}`);
    });
  }
  assert.deepEqual(found, [], `Style the box in ListSearch.css, not its input from outside:\n${found.join("\n")}`);
});

test("the allowed list is current: each file still exists and still needs it", () => {
  for (const rel of Object.keys(ALLOWED)) {
    const src = readFileSync(join(ROOT, rel), "utf8");
    assert.match(src, /type[=:]\s*\{?\s*["'`]search["'`]/, `${rel} no longer has a search input: drop it from ALLOWED`);
  }
});
