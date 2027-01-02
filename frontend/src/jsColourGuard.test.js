// ---- The JS colour guard (design system: colour) ----------------------------------------
// Colours are roles from tokens.css (docs/design-system/README.md, Colour). Stylelint bans
// hex and rgb() in stylesheets; this does the same for components and helpers: a hex
// colour or an rgb()/rgba()/hsl() in a .js/.jsx file fails, so a chart or inline style
// can't draw a colour the theme doesn't know. Charts read their colours through
// plotTheme.js (chartColors(), the cat-* and chart-* roles), which is the one place a
// colour may be resolved in JS; the logos keep their own drawing. What was there when the
// guard came in is in jsColourGuard.baseline.json; a file's count may only go down.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL(".", import.meta.url)).replace(/\/$/, "");
const BASELINE = JSON.parse(readFileSync(new URL("./jsColourGuard.baseline.json", import.meta.url), "utf8")).files;
// The files that may hold a colour value: the chart theme, our logo, and the sign-in
// page's Google mark (its colours are Google's, not ours).
const OWNERS = new Set(["plotTheme.js", "components/Logo.jsx", "views/Login.jsx"]);

function files(dir, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = `${dir}/${entry.name}`;
    if (entry.isDirectory()) { if (entry.name !== "node_modules") files(p, out); }
    else if (/\.jsx?$/.test(entry.name) && !entry.name.includes(".test.")) out.push(p);
  }
  return out;
}

// "line: value" for every colour literal outside comments.
export function colourLiterals(text) {
  const out = [];
  const code = text.replace(/\/\*[\s\S]*?\*\//g, (c) => c.replace(/[^\n]/g, " "));
  code.split("\n").forEach((line, i) => {
    const bare = line.replace(/(^|[^:"'`\\])\/\/.*$/, "$1");
    for (const m of bare.matchAll(/(?<![\w&/])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})(?![\w-])|\b(?:rgba?|hsla?)\(/g)) {
      if (/^#\d{3,4}$/.test(m[0])) continue; // an issue number (#156), not a colour
      out.push(`${i + 1}: ${m[0]}`);
    }
  });
  return out;
}

test("no hex or rgb() colour in JS outside plotTheme.js and the logo", () => {
  const counts = {};
  const found = {};
  for (const f of files(SRC)) {
    const r = f.slice(SRC.length + 1);
    if (OWNERS.has(r)) continue;
    const hits = colourLiterals(readFileSync(f, "utf8"));
    if (hits.length) { counts[r] = hits.length; found[r] = hits; }
  }
  const over = Object.entries(counts).filter(([f, n]) => n > (BASELINE[f] || 0)).map(([f, n]) => `${f}: ${n} (baseline ${BASELINE[f] || 0}): ${found[f].join(" | ")}`);
  assert.deepEqual(over, [], "use a colour role: var(--…) in a style, or plotTheme.js's helpers in a chart (docs/design-system/README.md, Colour)");
  const lower = Object.entries(BASELINE).filter(([f, n]) => (counts[f] || 0) < n).map(([f, n]) => `${f}: ${counts[f] || 0} < ${n}`);
  assert.deepEqual(lower, [], "fewer than the baseline: lower jsColourGuard.baseline.json to match");
});

test("the guard's pattern catches what it should", () => {
  const js = 'const a = "#1f6feb"; // #fff in a comment\n/* rgba(0,0,0,.1) */ const b = `rgba(0, 0, 0, 0.2)`;\nconst c = "see #156"; const u = "/a#top"; const d = { color: "#abc" };';
  assert.deepEqual(colourLiterals(js), ["1: #1f6feb", "2: rgba(", "3: #abc"]);
});
