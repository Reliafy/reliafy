// ---- The layout guard (design system: components/Layout.md) ----------------------------
// A rule that only lays things out in a row or a column (display: flex, a gap, and perhaps
// align-items, flex-wrap, justify-content or flex-direction) is what the layout utilities
// are for: `stack`, `cluster`, `actions` and their modifiers in utilities.css, or the
// Stack / Cluster / Actions components (components/ui/Layout.jsx). Before them there were
// about 300 such rules, each a class of its own.
// This counts them per stylesheet and fails if a file gains one. What's left is in
// layoutGuard.baseline.json; it may only shrink (move the element onto the utilities as
// you touch it, delete the rule, then lower the count). A new stylesheet starts at 0.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL(".", import.meta.url)).replace(/\/$/, "");
const BASELINE = JSON.parse(readFileSync(new URL("./layoutGuard.baseline.json", import.meta.url), "utf8")).files;
const SKIP = new Set(["tokens.css", "utilities.css"]);
const LAYOUT = new Set(["display", "gap", "row-gap", "column-gap", "align-items", "flex-wrap", "justify-content", "flex-direction", "flex-flow"]);

function cssFiles(dir, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = `${dir}/${entry.name}`;
    if (entry.isDirectory()) { if (entry.name !== "node_modules") cssFiles(p, out); }
    else if (entry.name.endsWith(".css") && !SKIP.has(entry.name)) out.push(p);
  }
  return out;
}

// The rules (innermost blocks, @media included) that set only flex layout and a gap.
export function layoutOnlyRules(css) {
  const src = css.replace(/\/\*[\s\S]*?\*\//g, "");
  const out = [];
  for (const m of src.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const sel = m[1].trim();
    if (sel.startsWith("@") || /^(from|to|\d+%)/.test(sel)) continue;
    const decls = m[2].split(";").map((d) => d.trim()).filter(Boolean).map((d) => {
      const i = d.indexOf(":");
      return [d.slice(0, i).trim().toLowerCase(), d.slice(i + 1).trim()];
    });
    if (!decls.length || !decls.every(([p]) => LAYOUT.has(p))) continue;
    const display = decls.find(([p]) => p === "display");
    if (!display || !/^(inline-)?flex$/.test(display[1])) continue;
    if (!decls.some(([p]) => /gap$/.test(p))) continue;
    out.push(sel.replace(/\s+/g, " "));
  }
  return out;
}

test("no new rule that only sets flex and a gap: use stack / cluster / actions", () => {
  const over = [];
  const lower = [];
  const seen = new Set();
  for (const f of cssFiles(SRC)) {
    const rel = f.slice(SRC.length + 1);
    seen.add(rel);
    const rules = layoutOnlyRules(readFileSync(f, "utf8"));
    const allowed = BASELINE[rel] ?? 0;
    if (rules.length > allowed) over.push(`${rel}: ${rules.length} (allowed ${allowed}): ${rules.slice(-3).join(" | ")}`);
    else if (rules.length < allowed) lower.push(`${rel}: ${allowed} → ${rules.length}`);
  }
  for (const r of Object.keys(BASELINE)) if (!seen.has(r)) lower.push(`${r} (the file is gone)`);
  assert.deepEqual(over, [], "give the element className=\"stack\" / \"cluster\" / \"actions\" (plus gap-N, items-*, justify-*, flex-nowrap) or use Stack / Cluster / Actions, and delete the rule (components/Layout.md)");
  assert.deepEqual(lower, [], "fewer layout-only rules now: lower these in layoutGuard.baseline.json");
});

test("layoutOnlyRules sees a flex-and-gap rule and nothing else", () => {
  assert.deepEqual(layoutOnlyRules(".a { display: flex; gap: var(--space-2); flex-wrap: wrap; }"), [".a"]);
  assert.deepEqual(layoutOnlyRules(".b { display: flex; flex-direction: column; gap: 0; align-items: center }"), [".b"]);
  assert.deepEqual(layoutOnlyRules(".c { display: flex; gap: var(--space-2); padding: var(--space-2); }"), []);
  assert.deepEqual(layoutOnlyRules(".d { display: grid; gap: var(--space-2); }"), []);
  assert.deepEqual(layoutOnlyRules(".e { display: flex; align-items: center; }"), []);
  assert.deepEqual(layoutOnlyRules("@media (max-width: 720px) { .f { display: inline-flex; gap: var(--space-1); } }"), [".f"]);
});
