// ---- The breakpoint guard (design system: Layout) -------------------------------
// The app has one phone breakpoint, 720px, and two wider steps (900px, 1100px),
// listed in docs/design-system/tokens.json under "breakpoint". CSS can't use var()
// in a media query, so the widths are written as numbers; this fails, naming the
// file and the width, when an @media query in a stylesheet or a media-query string
// in a component (matchMedia) uses any other width. max-width N pairs with
// min-width N+1, so no width gets both layouts. Container queries (@container)
// measure a pane, not the window, and are left alone.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL(".", import.meta.url)).replace(/\/$/, "");
const TOKENS = JSON.parse(readFileSync(new URL("../../docs/design-system/tokens.json", import.meta.url), "utf8"));
const WIDTHS = TOKENS.breakpoint.tokens.map((t) => parseInt(t.value, 10));
const ALLOWED = new Set(WIDTHS.flatMap((w) => [`max-width: ${w}px`, `min-width: ${w + 1}px`]));

function files(dir, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = `${dir}/${entry.name}`;
    if (entry.isDirectory()) { if (entry.name !== "node_modules") files(p, out); }
    else if (/\.(css|jsx?)$/.test(entry.name) && !entry.name.includes(".test.")) out.push(p);
  }
  return out;
}
const rel = (p) => p.slice(SRC.length + 1);
const WIDTH = /\b(max|min)-width:\s*([\d.]+)(px|rem|em)\b/g;

// Every width named by a media query in this file's text.
export function mediaWidths(text, isCss) {
  const queries = isCss
    ? [...text.matchAll(/@media[^{]*/g)].map((m) => m[0])
    : [...text.matchAll(/(["'`])(\([^"'`]*?(?:max|min)-width[^"'`]*)\1/g)].map((m) => m[2]);
  return queries.flatMap((q) => [...q.matchAll(WIDTH)].map((m) => `${m[1]}-width: ${m[2]}${m[3]}`));
}

test("the breakpoint tokens are the phone width and two wider steps", () => {
  assert.equal(WIDTHS[0], 720, "bp-phone is 720px (usePhone)");
  assert.deepEqual([...WIDTHS].sort((a, b) => a - b), WIDTHS, "listed smallest first");
});

test("media queries use only the allowed widths", () => {
  const bad = [];
  for (const f of files(SRC)) {
    const text = readFileSync(f, "utf8");
    for (const w of mediaWidths(text, f.endsWith(".css"))) if (!ALLOWED.has(w)) bad.push(`${rel(f)}: ${w}`);
  }
  assert.deepEqual(bad, [], `Use max-width ${WIDTHS.join("/")}px or min-width ${WIDTHS.map((w) => w + 1).join("/")}px `
    + "(docs/design-system/tokens.json, breakpoint), or a container query for a pane:\n" + bad.join("\n"));
});

test("usePhone is the phone breakpoint", () => {
  assert.match(readFileSync(`${SRC}/usePhone.js`, "utf8"), new RegExp(`\\(max-width: ${WIDTHS[0]}px\\)`));
});

test("the guard catches a stray width", () => {
  assert.deepEqual(mediaWidths("@media (max-width: 640px) { a { b: c } }", true), ["max-width: 640px"]);
  assert.deepEqual(mediaWidths('const NARROW = "(max-width: 600px), (hover: none)";', false), ["max-width: 600px"]);
  assert.deepEqual(mediaWidths("@container pane (max-width: 420px) { a { b: c } }", true), []);
});
