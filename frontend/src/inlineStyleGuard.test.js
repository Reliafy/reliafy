// ---- The inline style guard (design system: tokens) ------------------------------------
// Space, type size, radius, layers and motion come from tokens (docs/design-system/README.md),
// in a stylesheet or a component's prop, never typed into a JSX style={…}: a
// `style={{ marginTop: 12 }}` or `fontSize: "13px"` is a value stylelint can't see. This
// counts, per file, the style objects' margin, padding, gap, font size, line height,
// radius and z-index written as a number or a px/rem/em string (0 aside), and transition
// or animation times typed in s or ms, and fails if a file gains one. Use a class, or
// var(--space-N) / var(--fs-N) / var(--radius-*) / var(--z-*) / var(--duration-*) when the
// value really must be inline. The ones there when the guard came in are in
// inlineStyleGuard.baseline.json; a file's count may only go down.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL(".", import.meta.url)).replace(/\/$/, "");
const BASELINE = JSON.parse(readFileSync(new URL("./inlineStyleGuard.baseline.json", import.meta.url), "utf8")).files;

function files(dir, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = `${dir}/${entry.name}`;
    if (entry.isDirectory()) { if (entry.name !== "node_modules") files(p, out); }
    else if (/\.jsx?$/.test(entry.name) && !entry.name.includes(".test.")) out.push(p);
  }
  return out;
}

const TIME = /\b(transition\w*|animation\w*)\s*:\s*(["'`][^"'`]*?\d(ms|s)\b[^"'`]*["'`])/g;
const PROP = /\b(margin\w*|padding\w*|gap|rowGap|columnGap|fontSize|lineHeight|borderRadius|border\w*Radius|zIndex)\s*:\s*(-?\d*\.?\d+(?![\w.])|["'`][^"'`]*?\d(px|rem|em)\b[^"'`]*["'`])/g;

// The body of every style={{ … }} (braces matched, so a style may span lines).
function styleBodies(text) {
  const out = [];
  let i = text.indexOf("style={{");
  while (i >= 0) {
    let depth = 0, j = i + 6;
    for (; j < text.length; j++) {
      if (text[j] === "{") depth++;
      else if (text[j] === "}" && --depth === 0) break;
    }
    out.push({ body: text.slice(i + 7, j), line: text.slice(0, i).split("\n").length });
    i = text.indexOf("style={{", j);
  }
  return out;
}

// "line: prop: value" for every typed value in a file's inline styles.
export function typedInlineValues(text) {
  const out = [];
  for (const { body, line } of styleBodies(text)) {
    for (const m of [...body.matchAll(PROP), ...body.matchAll(TIME)]) {
      if (/^-?0*\.?0*$/.test(m[2])) continue; // 0
      out.push(`${line}: ${m[1]}: ${m[2]}`);
    }
  }
  return out;
}

test("no typed space, type size, radius or layer in a JSX style={}", () => {
  const counts = {};
  const found = {};
  for (const f of files(SRC)) {
    const hits = typedInlineValues(readFileSync(f, "utf8"));
    if (hits.length) { counts[f.slice(SRC.length + 1)] = hits.length; found[f.slice(SRC.length + 1)] = hits; }
  }
  const over = Object.entries(counts).filter(([f, n]) => n > (BASELINE[f] || 0)).map(([f, n]) => `${f}: ${n} (baseline ${BASELINE[f] || 0}): ${found[f].join(" | ")}`);
  assert.deepEqual(over, [], "use a class, or a token (var(--space-N), var(--fs-N), var(--radius-*), var(--z-*)), not a typed value in style={}");
  const lower = Object.entries(BASELINE).filter(([f, n]) => (counts[f] || 0) < n).map(([f, n]) => `${f}: ${counts[f] || 0} < ${n}`);
  assert.deepEqual(lower, [], "fewer than the baseline: lower inlineStyleGuard.baseline.json to match");
});

test("the guard's pattern catches what it should", () => {
  const jsx = '<div style={{ marginTop: 12, padding: "8px 0" }} />\n<p style={{\n  fontSize: "13px",\n  gap: "var(--space-2)",\n  margin: 0,\n  zIndex: 5,\n  width: 40, transition: "opacity .2s" }}>';
  assert.deepEqual(typedInlineValues(jsx), ["1: marginTop: 12", "1: padding: \"8px 0\"", "2: fontSize: \"13px\"", "2: zIndex: 5", "2: transition: \"opacity .2s\""]);
});
