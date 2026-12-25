// ---- The line-height guard (design system: Type) -------------------------------------
// A type size never comes alone: fs-N goes with lh-N (docs/design-system/README.md, Type),
// so a rule that sets `font-size` sets `line-height` too (or uses the `font` shorthand),
// otherwise the text takes whatever line height it inherits and the pair falls off the
// scale. This counts, per stylesheet, the rules with a font-size and no line height and
// fails if a file gains one. What was there when the guard came in is in
// lineHeightGuard.baseline.json; a file's count may only go down (lower it when you fix one).
// And the pair is one step of the scale: fs-13 with lh-13. A step is named after its size, not
// after its pixels (lh-20 is 28 px, for 20 px text), so a wrong one is easy to write and hard to
// see. None is left, so that count is always 0.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL(".", import.meta.url)).replace(/\/$/, "");
const BASELINE = JSON.parse(readFileSync(new URL("./lineHeightGuard.baseline.json", import.meta.url), "utf8")).files;

function files(dir, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = `${dir}/${entry.name}`;
    if (entry.isDirectory()) { if (entry.name !== "node_modules") files(p, out); }
    else if (entry.name.endsWith(".css") && entry.name !== "tokens.css") out.push(p);
  }
  return out;
}

// The selectors of the rules that set a font size with no line height.
export function sizeWithoutLineHeight(css) {
  const out = [];
  const text = css.replace(/\/\*[\s\S]*?\*\//g, "");
  for (const m of text.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const sel = m[1].trim().replace(/\s+/g, " ");
    if (sel.startsWith("@")) continue;
    const body = m[2];
    const size = /(^|[;\s])font-size\s*:\s*([^;]+)/.exec(body);
    if (!size || /^(inherit|unset|initial)$/.test(size[2].trim())) continue;
    if (/(^|[;\s])(line-height|font)\s*:/.test(body)) continue;
    out.push(sel);
  }
  return out;
}

// The rules whose font size and line height are two different steps ("fs-13 with lh-20").
export function mismatchedSteps(css) {
  const out = [];
  const text = css.replace(/\/\*[\s\S]*?\*\//g, "");
  for (const m of text.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    // The last one written in a rule is the one that counts.
    const step = (prop, token) => [...m[2].matchAll(new RegExp(`(?:^|[;\\s])${prop}\\s*:\\s*var\\(--${token}-(\\w+)\\)`, "g"))].at(-1)?.[1];
    const size = step("font-size", "fs");
    const line = step("line-height", "lh");
    if (size && line && size !== line) out.push(`${m[1].trim().replace(/\s+/g, " ")}: fs-${size} with lh-${line}`);
  }
  return out;
}

test("a font size's line height is its own step", () => {
  const wrong = files(SRC).flatMap((f) => mismatchedSteps(readFileSync(f, "utf8")).map((x) => `${f.slice(SRC.length + 1)}: ${x}`));
  assert.deepEqual(wrong, [], "fs-N goes with lh-N (docs/design-system/README.md, Type)");
});

test("a font size comes with its line height", () => {
  const counts = {};
  for (const f of files(SRC)) {
    const n = sizeWithoutLineHeight(readFileSync(f, "utf8")).length;
    if (n) counts[f.slice(SRC.length + 1)] = n;
  }
  const over = Object.entries(counts).filter(([f, n]) => n > (BASELINE[f] || 0)).map(([f, n]) => `${f}: ${n} (baseline ${BASELINE[f] || 0}): ${sizeWithoutLineHeight(readFileSync(`${SRC}/${f}`, "utf8")).join(" | ")}`);
  assert.deepEqual(over, [], "set line-height: var(--lh-N) beside font-size: var(--fs-N) (docs/design-system/README.md, Type)");
  const lower = Object.entries(BASELINE).filter(([f, n]) => (counts[f] || 0) < n).map(([f, n]) => `${f}: ${counts[f] || 0} < ${n}`);
  assert.deepEqual(lower, [], "fewer than the baseline: lower lineHeightGuard.baseline.json to match");
});

test("the guard's pattern catches what it should", () => {
  const css = ".a { font-size: var(--fs-2); }\n.b { font-size: var(--fs-2); line-height: var(--lh-2); }\n.c { font: inherit; }\n.d { font-size: inherit; }\n@media (max-width: 720px) { .e { color: red; font-size: var(--fs-3) } }";
  assert.deepEqual(sizeWithoutLineHeight(css), [".a", ".e"]);
  const steps = ".a { font-size: var(--fs-13); line-height: var(--lh-13); }\n.b { font-size: var(--fs-13); line-height: var(--lh-20); }\n@media print { .c { line-height: var(--lh-14) !important; font-size: var(--fs-12) } }\n.d { font-size: var(--fs-13); line-height: 1.2; }\n.e { font-size: var(--fs-2xl); line-height: var(--lh-2xl); }\n/* .f { font-size: var(--fs-13); line-height: var(--lh-20); } */";
  assert.deepEqual(mismatchedSteps(steps), [".b: fs-13 with lh-20", ".c: fs-12 with lh-14"]);
});
