// ---- The empty-state guard (design system role 4) -----------------------------
// An empty list, tab, panel or page is <EmptyState> (components/ui/EmptyState.jsx,
// docs/design-system/components/EmptyState.md): the block form with a title, a
// line, the ways to add the first one and the guide, or `inline` for one quiet
// line. This fails, naming the file, when a component or stylesheet brings back
// an empty class of its own:
//   - `empty` / `card empty` (the old shared class) or `section-empty*`;
//   - any `*-empty`, `empty-*` or `*-none` class (the old one-offs: home-none,
//     fr-empty, ds-part-empty, rsw-empty, tp-empty, team-empty, chat-empty,
//     pk-empty, rbd-empty, sg-empty, …), in JSX or as a CSS selector;
//   - the retired components TabLanding and TabEmptyState.
// Left on purpose (ALLOWED below, each with its reason): words that are a
// control's own text or a cell's missing value, not an empty state.
import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL("..", import.meta.url)).replace(/\/$/, "");

// A class name that is an empty state of its own.
const EMPTY_CLASS = /^(?:empty|[\w-]+-empty|empty-[\w-]+|[\w-]+-empty-[\w-]+|[\w-]+-none)$/;

// Classes that match the pattern but aren't empty states, and why.
const ALLOWED = {
  "empty-state": "the shared component's own classes",
  "mf-flex-none": "a layout utility (flex: none), not an empty state",
  "sel-none": "a searchable Select's own no-match row, inside the control",
  "cf-none": "a column filter's own no-match row, inside the control",
  "rt-none": "a dash for a missing note in a readings table cell",
  "ms-rec-none": "a dash for a missing value in a measurements table cell",
  "ds-tu-none": "a dash for a missing time unit in a datasets table cell",
  "chip-empty": "a dashed chip that is the control to add an RCM decision",
  "tt-empty-hint": "a tree-table grid cell's hint, inside the grid",
  "rbd-comp-empty": "the words inside a block on the RBD canvas",
  "rim-empty": "an RCM worksheet field's placeholder value",
  "rw-notes-none": "an RCM worksheet field's value (\"None\")",
  "is-none": "a state modifier on the RBD bounds note (no bounds to show), not a block",
  "is-empty": "a state modifier on a toast with no message (hidden), not a block",
  "rw-basedon-none": "an RCM worksheet cell's value (\"nothing linked yet\")",
};
const allowed = (c) => c in ALLOWED || c.startsWith("empty-state");

function files(dir, ext, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = `${dir}/${entry.name}`;
    if (entry.isDirectory()) files(p, ext, out);
    else if (entry.name.endsWith(ext) && !entry.name.includes(".test.")) out.push(p);
  }
  return out;
}
const rel = (p) => p.slice(SRC.length + 1);

// Every class token written in a className string or template (static parts only).
export function jsxClasses(src) {
  const out = [];
  for (const m of src.matchAll(/className=(?:"([^"]*)"|\{\s*`([^`]*)`|\{([^}]*)\})/g)) {
    const text = m[1] ?? m[2] ?? (m[3].match(/"[^"]*"|'[^']*'|`[^`]*`/g) || []).join(" ");
    for (const c of text.replace(/\$\{[^}]*\}/g, " ").replace(/["'`]/g, " ").split(/\s+/)) if (c) out.push(c);
  }
  return out;
}

export function cssClasses(src) {
  const out = [];
  const noComments = src.replace(/\/\*[\s\S]*?\*\//g, "");
  for (const block of noComments.matchAll(/([^{}]+)\{/g)) {
    for (const m of block[1].matchAll(/\.(-?[_a-zA-Z][\w-]*)/g)) out.push(m[1]);
  }
  return out;
}

test("no empty class of its own in a component: use <EmptyState>", () => {
  const found = [];
  for (const f of files(SRC, ".jsx")) {
    for (const c of jsxClasses(readFileSync(f, "utf8"))) {
      if (EMPTY_CLASS.test(c) && !allowed(c)) found.push(`${rel(f)}: ${c}`);
    }
  }
  assert.deepEqual([...new Set(found)], [], "use <EmptyState> (components/ui/EmptyState.jsx), or <EmptyState inline> for one line");
});

test("no empty class of its own in a stylesheet", () => {
  const found = [];
  for (const f of files(SRC, ".css")) {
    for (const c of cssClasses(readFileSync(f, "utf8"))) {
      if (EMPTY_CLASS.test(c) && !allowed(c)) found.push(`${rel(f)}: .${c}`);
    }
  }
  assert.deepEqual([...new Set(found)], []);
});

test("the retired empty components stay gone", () => {
  assert.equal(existsSync(`${SRC}/components/TabLanding.jsx`), false, "TabLanding grew into EmptyState");
  const found = [];
  for (const f of files(SRC, ".jsx")) {
    const src = readFileSync(f, "utf8");
    if (/\bTabLanding\b|\bTabEmptyState\b/.test(src)) found.push(rel(f));
  }
  assert.deepEqual(found, []);
});

test("the guard catches the old copies and lets the allowed ones through", () => {
  const bad = (s) => jsxClasses(s).filter((c) => EMPTY_CLASS.test(c) && !allowed(c));
  assert.deepEqual(bad('<div className="card empty">'), ["empty"]);
  assert.deepEqual(bad('<p className="home-none">'), ["home-none"]);
  assert.deepEqual(bad('<div className={`card sg-empty ${x}`}>'), ["sg-empty"]);
  assert.deepEqual(bad('<div className={"pr " + (a ? "pr-none" : "")}>'), ["pr-none"]);
  assert.deepEqual(bad('<p className="chat-empty-head">'), ["chat-empty-head"]);
  assert.deepEqual(bad('<p className="section-empty-more">'), ["section-empty-more"]);
  assert.deepEqual(bad('<p className="empty-state-inline home-note">'), []);
  assert.deepEqual(bad('<Chip className="chip-empty">'), []);
  assert.deepEqual(cssClasses(".tp-empty .card, .x { margin: 0 }").filter((c) => EMPTY_CLASS.test(c)), ["tp-empty"]);
});
