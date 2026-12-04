// ---- The dead CSS guard (design system) --------------------------------------------------
// A class a stylesheet styles but nothing writes is dead weight: it keeps an old look
// alive for the next person to copy, and hides which rules still matter. This collects
// every class selector in src/**/*.css and fails on one that no .js/.jsx/.html/.md file
// in src (or index.html) names, as a whole word in any string. A class built at run time
// from a prefix (`chip-${kind}`, "is-" + state) counts as used when the source has that
// prefix before a `${` or a `+`; the other libraries' own classes (Plotly, React Flow,
// cytoscape) are listed below, and the spacing utilities (utilities.css) are a whole scale
// on purpose. What was dead when the guard came in is in
// deadCssGuard.baseline.json, per stylesheet; it may only shrink: delete the rule, or,
// when the class turns out to be used, take it off the list.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL(".", import.meta.url)).replace(/\/$/, "");
const BASELINE = JSON.parse(readFileSync(new URL("./deadCssGuard.baseline.json", import.meta.url), "utf8")).files;
// Classes another library draws, not our components.
const LIBRARY = /^(react-flow|connecting(from|to)$|js-plotly|plotly|modebar|main-svg|legend|cartesianlayer|xtick|ytick|gtitle|hovertext|cy-|leaflet|marked)/;

// Stylesheets that are a whole scale on purpose (every step of the spacing utilities),
// or generated.
const SCALES = new Set(["tokens.css", "utilities.css"]);

function files(dir, test, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = `${dir}/${entry.name}`;
    if (entry.isDirectory()) { if (entry.name !== "node_modules") files(p, test, out); }
    else if (test(entry.name)) out.push(p);
  }
  return out;
}

// Every class a stylesheet's selectors name.
export function cssClasses(css) {
  const out = new Set();
  const text = css.replace(/\/\*[\s\S]*?\*\//g, "").replace(/url\([^)]*\)/g, "").replace(/"[^"]*"|'[^']*'/g, '""');
  for (const m of text.matchAll(/([^{}]+)\{/g)) {
    const sel = m[1];
    if (/^\s*@/.test(sel) || /^\s*(from|to|\d+%)/.test(sel)) continue;
    for (const c of sel.matchAll(/\.(-?[_a-zA-Z][\w-]*)/g)) out.add(c[1]);
  }
  return out;
}

// The words the source writes, and the prefixes it builds class names from.
export function sourceNames(texts) {
  const words = new Set();
  const prefixes = new Set();
  for (const t of texts) {
    for (const m of t.matchAll(/[\w-]+/g)) words.add(m[0]);
    for (const m of t.matchAll(/([\w-]+-)(?:\$\{|["'`]\s*\+)/g)) prefixes.add(m[1]);
  }
  return { words, prefixes };
}

export function deadClasses(css, { words, prefixes }) {
  return [...cssClasses(css)].filter((c) => !words.has(c) && !LIBRARY.test(c) && ![...prefixes].some((p) => c.startsWith(p))).sort();
}

test("no class is styled that nothing uses", () => {
  const texts = files(SRC, (n) => /\.(jsx?|html|md)$/.test(n) && !n.includes(".test.")).map((f) => readFileSync(f, "utf8"));
  texts.push(readFileSync(new URL("../index.html", import.meta.url), "utf8"));
  const names = sourceNames(texts);
  const added = [];
  const gone = [];
  const seen = new Set();
  for (const f of files(SRC, (n) => n.endsWith(".css") && !SCALES.has(n))) {
    const r = f.slice(SRC.length + 1);
    seen.add(r);
    const dead = deadClasses(readFileSync(f, "utf8"), names);
    const known = new Set(BASELINE[r] || []);
    for (const c of dead) if (!known.has(c)) added.push(`${r}: .${c}`);
    for (const c of known) if (!dead.includes(c)) gone.push(`${r}: .${c}`);
  }
  for (const r of Object.keys(BASELINE)) if (!seen.has(r)) gone.push(`${r} (the file is gone)`);
  assert.deepEqual(added, [], "these classes are styled but nothing uses them: delete the rules (or, for a name built at run time, write its prefix before the ${…})");
  assert.deepEqual(gone, [], "these are used now or gone: take them out of deadCssGuard.baseline.json");
});

test("the guard's patterns catch what they should", () => {
  const css = ".a, .b:hover > .c { x: 1 }\n@media (max-width: 1px) { .d { y: url(a.png) } }\n.chip-ok {}\n.react-flow__node {}\n.e { content: \".f\"; }";
  assert.deepEqual([...cssClasses(css)].sort(), ["a", "b", "c", "chip-ok", "d", "e", "react-flow__node"]);
  const names = sourceNames(['<div className="a c">', "cx(`chip-${kind}`)"]);
  assert.deepEqual(deadClasses(css, names), ["b", "d", "e"]);
});
