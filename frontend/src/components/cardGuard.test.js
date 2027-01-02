// ---- The card guard (design system: Card) -------------------------------------------
// A card is the shared `Card` (components/ui/Card.jsx): size "page" (24px padding, the
// hairline shadow) or "inner" (a border, no shadow, 16px or 12px padding), and a section
// standing on its own on a page is `Panel.Section page`
// (docs/design-system/components/Card.md). This fails, naming the file:
//   - when a component writes the `card` class itself (className="card …"), instead of
//     <Card> or cardClass() (ui/Card.jsx), or uses the retired `maint-card`;
//   - when a stylesheet draws a new box of its own: a rule with a 1px solid border, a
//     large radius (radius-lg, or 8–16px) and padding, outside Card's and Panel's own
//     styles. The boxes left are listed in cardGuard.baseline.json, each group with why;
//     the list may only shrink (a box that's gone must leave the list too).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL("..", import.meta.url)).replace(/\/$/, "");
const BASELINE = JSON.parse(readFileSync(new URL("./cardGuard.baseline.json", import.meta.url), "utf8"));

// Files that may write the card class: the component itself, and EmptyState's `card` prop.
const CARD_OWNERS = new Set(["components/ui/Card.jsx", "components/ui/EmptyState.jsx"]);
// Stylesheets whose boxes are a shared component's own.
const BOX_OWNERS = (file) => file.startsWith("components/ui/") || file === "components/Panel.css";
const CARD_RULE = /^\.card(-inner)?(\.card-inner-sm)?$/;

function files(dir, ext, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = `${dir}/${entry.name}`;
    if (entry.isDirectory()) { if (entry.name !== "node_modules") files(p, ext, out); }
    else if (entry.name.endsWith(ext) && !entry.name.includes(".test.")) out.push(p);
  }
  return out;
}
const rel = (p) => p.slice(SRC.length + 1);

// The string literals in a line's className={…} or className="…", and in cx(…) calls.
function classStrings(line) {
  const out = [];
  for (const m of line.matchAll(/className=("[^"]*"|\{.*)|\bcx\((.*)/g)) {
    const expr = m[1] || m[2] || "";
    for (const lit of expr.match(/"[^"]*"|'[^']*'|`[^`]*`/g) || []) out.push(lit.slice(1, -1).replace(/\$\{[^}]*\}/g, " "));
  }
  return out;
}

export function ownCardClass(text) {
  const hits = [];
  text.split("\n").forEach((line, i) => {
    if (/^\s*(\/\/|\*)/.test(line)) return;
    if (classStrings(line).some((s) => /(^|\s)(card|maint-card)(\s|$)/.test(s))) hits.push(i + 1);
  });
  return hits;
}

// Every rule that draws a box of its own: "file: selector".
export function ownBoxes(file, css) {
  const out = [];
  const text = css.replace(/\/\*[\s\S]*?\*\//g, "");
  for (const m of text.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const sel = m[1].trim().replace(/\s+/g, " ");
    const body = m[2];
    if (sel.startsWith("@") || CARD_RULE.test(sel)) continue;
    const border = /(^|[;\s])border\s*:\s*1px[^;]*solid/.test(body);
    const radius = /border-radius\s*:\s*([^;]+)/.exec(body);
    const pad = /(^|[;\s])padding\s*:\s*([^;]+)/.exec(body);
    if (border && radius && /radius-lg|\b(8|10|12|14|16)px/.test(radius[1]) && pad && !/^0(px)?$/.test(pad[2].trim())) {
      out.push(`${file}: ${sel}`);
    }
  }
  return out;
}

test("no component writes the card class itself", () => {
  const over = [];
  for (const f of [...files(SRC, ".jsx"), ...files(SRC, ".js")]) {
    if (CARD_OWNERS.has(rel(f))) continue;
    const hits = ownCardClass(readFileSync(f, "utf8"));
    if (hits.length) over.push(`${rel(f)}:${hits.join(",")}`);
  }
  assert.deepEqual(over, [], "a card is <Card> (or cardClass()) from components/ui/Card.jsx; a section on its own is Panel.Section page: docs/design-system/components/Card.md");
});

test("no stylesheet uses the retired maint-card", () => {
  const over = files(SRC, ".css").filter((f) => /\.maint-card(?![\w-])/.test(readFileSync(f, "utf8"))).map(rel);
  assert.deepEqual(over, [], "a section standing on its own is Panel.Section page (Panel.css)");
});

test("no new own-box classes: a box is Card size=\"inner\"", () => {
  const found = [];
  for (const f of files(SRC, ".css")) {
    const r = rel(f);
    if (BOX_OWNERS(r)) continue;
    found.push(...ownBoxes(r, readFileSync(f, "utf8")));
  }
  const known = new Set(Object.values(BASELINE.boxes).flat());
  const added = found.filter((b) => !known.has(b));
  const gone = [...known].filter((b) => !found.includes(b));
  assert.deepEqual(added, [], "a box inside a card or a pane is <Card size=\"inner\"> (pad \"sm\" or \"md\"), not a class of its own: docs/design-system/components/Card.md");
  assert.deepEqual(gone, [], "these boxes are gone: take them out of cardGuard.baseline.json");
});

test("the guard's patterns catch what they should", () => {
  assert.deepEqual(ownCardClass('<div className="card x">\n<div className={"card " + a}>\n<div className="card-head">'), [1, 2]);
  assert.deepEqual(ownCardClass('// className="card"\n<Section className="maint-card">'), [2]);
  assert.deepEqual(ownBoxes("a.css", ".x { border: 1px solid var(--border); border-radius: var(--radius-lg); padding: var(--space-3); }\n.card { border: 1px solid; border-radius: var(--radius-lg); padding: 24px; }\n.y { border: 1px solid; border-radius: var(--radius-md); padding: 4px; }"), ["a.css: .x"]);
});
