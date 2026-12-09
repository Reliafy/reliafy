// ---- The loading guard (design system role 5) ---------------------------------
// A loading state is <Loading> (docs/design-system/components/Loading.md): the
// block rows, or `<Loading inline as="p" label="Loading the models…" />` for a
// line of text. It carries role="status" (announced politely) and `view-loading`
// (what the smoke suite waits on), which a hand-written paragraph doesn't.
// This fails, naming the file, when a component writes its own:
//   - a "Loading …", "Reading …" or "Opening …" line in a <p>, <span> or <div>
//     of its own (the old copies were styled with lib-date, muted-line,
//     rim-tquiet, dsp-quiet, sg-note, hint, card empty, chat-empty-head, …);
//   - a spinner of its own (rbd-save-spin, or any *-spin / spinner class):
//     a save in progress is its status words, its dot pulsing.
// Left on purpose (ALLOWED below, each with its reason). Words that are a
// control's own label (a button's "Loading…", a select's first <option>, a
// placeholder, a count line) aren't matched: they can't hold a component.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { readStyles } from "../styles/chain.js";

const SRC = fileURLToPath(new URL("..", import.meta.url));

// A hand-written loading line: the element's text starts with the wait word and ends with "…".
const HAND_LINE = /<(p|span|div)\b([^>]*)>\s*(?:Loading|Reading|Opening)\b[^<]*…\s*<\/\1>/g;
const OWN_SPINNER = /className=["{`][^"}`]*\b[\w-]*(?:-spin|spinner)\b/g;

// Classes whose wait line stays as it is, and why.
const ALLOWED = {
  // The drop zone's own big label changes to "Reading the dataset…" while the
  // file is parsed: it is the control's text, in the control.
  "dz-big": "a drop zone's own label",
  // The words a screen reader hears inside a block of wait rows drawn by hand
  // around <Loading label={null}> (Home's grey cards).
  "sr-only": "the spoken label of a block of wait rows",
};

function jsxFiles(dir, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = `${dir}/${entry.name}`;
    if (entry.isDirectory()) jsxFiles(p, out);
    else if (entry.name.endsWith(".jsx") && !entry.name.includes(".test.")) out.push(p);
  }
  return out;
}

const rel = (p) => p.slice(SRC.length).replace(/^\/+/, "");

test("no hand-written loading line: each one is <Loading inline>", () => {
  const found = [];
  for (const f of jsxFiles(SRC.replace(/\/$/, ""))) {
    if (f.endsWith("/ui/Loading.jsx")) continue;
    const src = readFileSync(f, "utf8");
    for (const m of src.matchAll(HAND_LINE)) {
      const classes = (m[2].match(/className="([^"]*)"/)?.[1] || "").split(/\s+/);
      if (classes.some((c) => c in ALLOWED)) continue;
      found.push(`${rel(f)}: ${m[0]}`);
    }
  }
  assert.deepEqual(found, [], "use <Loading inline as=\"p\" label=\"…\" /> (components/ui/Loading.jsx)");
});

test("no spinner of its own", () => {
  const found = [];
  for (const f of jsxFiles(SRC.replace(/\/$/, ""))) {
    const src = readFileSync(f, "utf8");
    for (const m of src.matchAll(OWN_SPINNER)) found.push(`${rel(f)}: ${m[0]}`);
  }
  assert.deepEqual(found, []);
  const css = readStyles();
  assert.doesNotMatch(css, /\.rbd-save-spin\b|@keyframes rbd-spin\b/);
});

test("the guard catches a hand-written line and lets the allowed ones through", () => {
  const hit = (s) => [...s.matchAll(HAND_LINE)].length;
  assert.equal(hit('<p className="lib-date">Loading the tree…</p>'), 1);
  assert.equal(hit('<p className="rim-tquiet">Reading its covariates…</p>'), 1);
  assert.equal(hit('<div className="card empty">Loading the report…</div>'), 1);
  assert.equal(hit('<Loading inline as="p" label="Loading the tree…" />'), 0);
  assert.equal(hit("<option value=\"\">Loading…</option>"), 0);
  assert.equal([...'<span className="rbd-save-icon rbd-save-spin" />'.matchAll(OWN_SPINNER)].length, 1);
});

test("inline Loading is announced politely and marked for the smoke suite", () => {
  const src = readFileSync(`${SRC}/components/ui/Loading.jsx`, "utf8");
  assert.match(src, /"loading-inline view-loading"[^>]*role="status"/);
});
