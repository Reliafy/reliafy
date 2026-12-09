// ---- The plain-button guard (design system: Button, "Plain buttons") ----------
// A <button> that draws nothing of its own (a row, a title, a disclosure, a
// text action) takes the shared `plain` class (`button:where(.plain)` in
// index.css): no fill, border, shadow or padding, the font and colour of where
// it sits. Before it, 60-odd rules each wrote the same reset again
// (`background: none; border: 0; box-shadow: none; …`, or `all: unset`).
// This counts, per stylesheet, the rules that still write the reset themselves:
// a rule setting all three of background none/transparent, border none/0 and
// box-shadow none, or `all: unset`. A file may only go down (move a rule onto
// `plain` as you touch it, then lower its count here); a new file starts at 0.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL("..", import.meta.url)).replace(/\/$/, "");

// What's left (December 2026: 15 rules, from 52, then 43). May only shrink. Seven are
// not buttons (a search box's input, a panel drawn bare inside another, a table wrapper, a
// diagram node, a joined field); the buttons left are the menu items (`ovm-item`, the RBD canvas menu's), the
// link variant itself (`button.link`), the list's row icons (`.lib-acts .act`), the
// public page's Select trigger and three of the Explorer's own. They count all the same.
const BASELINE = {
  "components/GlobalSearch.css": 1,
  "components/ListSearch.css": 1,
  "components/TreeDetail.css": 1,
  "styles/buttons.css": 1,
  "styles/forms.css": 1,
  "styles/library.css": 1,
  "styles/rbd-canvas.css": 2,
  "styles/settings-model.css": 1,
  "table.css": 1,
  "views/AssetExplorer.css": 3,
  "views/Maintenance.css": 1,
  "views/PublicPage.css": 1,
};

const RESET_BG = /(?:^|[;{\s])background(?:-color)?\s*:\s*(?:none|transparent)\s*(?:;|$)/m;
const RESET_BORDER = /(?:^|[;{\s])border\s*:\s*(?:none|0)\s*(?:;|$)/m;
const RESET_SHADOW = /(?:^|[;{\s])box-shadow\s*:\s*none\s*(?:;|$)/m;
const ALL_UNSET = /(?:^|[;{\s])all\s*:\s*unset/m;

function cssFiles(dir, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = `${dir}/${entry.name}`;
    if (entry.isDirectory()) cssFiles(p, out);
    else if (entry.name.endsWith(".css") && entry.name !== "tokens.css") out.push(p);
  }
  return out;
}

export function countResets(css) {
  const src = css.replace(/\/\*[\s\S]*?\*\//g, "");
  let n = 0;
  for (const m of src.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const sel = m[1].trim(), body = m[2];
    if (sel.startsWith("@") || /:where\(\.plain\)/.test(sel)) continue;
    if (ALL_UNSET.test(body) || (RESET_BG.test(body) && RESET_BORDER.test(body) && RESET_SHADOW.test(body))) n += 1;
  }
  return n;
}

test("no new hand-written button reset: use the shared `plain` class", () => {
  const over = [];
  for (const f of cssFiles(SRC)) {
    const rel = f.slice(SRC.length + 1);
    const n = countResets(readFileSync(f, "utf8"));
    const allowed = BASELINE[rel] ?? 0;
    if (n > allowed) over.push(`${rel}: ${n} rules write the reset themselves (allowed ${allowed})`);
  }
  assert.deepEqual(over, [], "give the <button> className=\"plain …\" and drop background/border/box-shadow/padding/font resets from its rule (Button.md, Plain buttons)");
});

test("countResets sees the reset and skips the shared rule", () => {
  assert.equal(countResets(".a { background: none; border: 0; box-shadow: none; }"), 1);
  assert.equal(countResets(".b { all: unset; cursor: pointer; }"), 1);
  assert.equal(countResets(".c { background: none; border: 0; }"), 0);
  assert.equal(countResets("button:where(.plain) { background: none; border: 0; box-shadow: none; }"), 0);
});
