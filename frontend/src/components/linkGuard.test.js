// ---- The link guard (design system: Link) -------------------------------------------
// A link has one look (docs/design-system/components/Link.md, the links block at the top
// of index.css): in running text a bare <a>/<Link> or `link` (on an <a>, a <Link> or a
// <button>), accent and underlined; standing alone `link quiet`, underlined on hover;
// `sm` for 13px. A row name, menu entry, breadcrumb or tab takes its look from its own
// shared class. This fails, naming the file:
//   - when a component uses a retired link class again (RETIRED below);
//   - when a stylesheet defines one again, or restyles links inside a container that
//     used to carry its own link look (RETIRED_CONTEXTS);
//   - when a stylesheet sets `text-decoration` (underline or none) more often than
//     linkGuard.baseline.json allows for it. That count may only shrink: a new link look
//     is a new underline rule, so use `link` / `link quiet` instead;
//   - when the rendered count of underlined stand-alone links allowed by
//     smoke/links.allow.json (measured by smoke/standalonelinks.spec.js at 1280 px)
//     rises above the baseline's `standalone`. It may only fall: fix a link, lower both.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL("..", import.meta.url)).replace(/\/$/, "");
const BASELINE = JSON.parse(readFileSync(new URL("./linkGuard.baseline.json", import.meta.url), "utf8"));

// Retired December 2026: each was its own copy of the link look.
export const RETIRED = ["evidence-link", "linkish", "lib-link", "guide-full-link"];
// Containers whose `a` had its own colour or underline rule (now the base link look).
const RETIRED_CONTEXTS = [
  ".saved-note a", ".home-note a", ".first-run-more a", ".first-run-agent a", ".recent-models-head a",
  ".rbd-run-quote a", ".rbd-runs-history a", ".rbd-runs-kept a", "a.home-panel-all",
  ".first-run-more button.link",
];

function files(dir, ext, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = `${dir}/${entry.name}`;
    if (entry.isDirectory()) { if (entry.name !== "node_modules") files(p, ext, out); }
    else if (entry.name.endsWith(ext) && !entry.name.includes(".test.")) out.push(p);
  }
  return out;
}
const rel = (p) => p.slice(SRC.length + 1);
const word = (c) => new RegExp(`(?<![\\w-])${c}(?![\\w-])`);
const css = (f) => readFileSync(f, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");

export function decorations(text) {
  return [...text.matchAll(/text-decoration(?:-line)?\s*:\s*(?:underline|none)\b/g)].length;
}

test("no component uses a retired link class", () => {
  const over = [];
  for (const f of [...files(SRC, ".jsx"), ...files(SRC, ".js")]) {
    const text = readFileSync(f, "utf8");
    const got = RETIRED.filter((c) => word(c).test(text));
    if (got.length) over.push(`${rel(f)}: ${got.join(", ")}`);
  }
  assert.deepEqual(over, [], "use `link` or `link quiet`: docs/design-system/components/Link.md");
});

test("no stylesheet brings a retired link look back", () => {
  const over = [];
  for (const f of files(SRC, ".css")) {
    const text = css(f);
    const names = new Set([...text.matchAll(/\.([a-z][\w-]*)/g)].map((m) => m[1]));
    const bad = RETIRED.filter((c) => names.has(c));
    for (const sel of RETIRED_CONTEXTS) {
      const re = new RegExp(`${sel.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![\\w-])[^{,]*[{,]`);
      if (re.test(text)) bad.push(sel);
    }
    if (bad.length) over.push(`${rel(f)}: ${bad.join(", ")}`);
  }
  assert.deepEqual(over, []);
});

test("underline rules only shrink (linkGuard.baseline.json)", () => {
  const over = [];
  for (const f of files(SRC, ".css")) {
    const name = rel(f);
    const got = decorations(css(f));
    const allowed = BASELINE.decorations[name] || 0;
    if (got > allowed) over.push(`${name}: ${got} text-decoration rules (allowed ${allowed}); use \`link\` / \`link quiet\``);
    else if (got < allowed) over.push(`${name}: down to ${got}; lower linkGuard.baseline.json to match`);
  }
  for (const name of Object.keys(BASELINE.decorations)) {
    if (!files(SRC, ".css").some((f) => rel(f) === name)) over.push(`${name}: gone; remove it from linkGuard.baseline.json`);
  }
  assert.deepEqual(over, []);
});

test("underlined stand-alone links: the allowed count only falls (smoke/links.allow.json)", () => {
  const allow = JSON.parse(readFileSync(new URL("../../smoke/links.allow.json", import.meta.url), "utf8")).pages;
  const total = Object.values(allow).reduce((a, n) => a + n, 0);
  for (const [page, n] of Object.entries(allow)) assert.ok(Number.isInteger(n) && n > 0, `${page}: a count above 0, or take it out`);
  assert.ok(Number.isInteger(BASELINE.standalone), "linkGuard.baseline.json: standalone");
  assert.ok(total <= BASELINE.standalone, `links.allow.json allows ${total} underlined stand-alone links, over the baseline's ${BASELINE.standalone}: mark the link \`link quiet\``);
  assert.equal(total, BASELINE.standalone, `links.allow.json is down to ${total}: lower linkGuard.baseline.json's standalone to match`);
});

test("the guard counts underline and none, not line-through", () => {
  assert.equal(decorations("a { text-decoration: underline; } b { text-decoration: none }"), 2);
  assert.equal(decorations("s { text-decoration: line-through; }"), 0);
  assert.equal(decorations("a { text-decoration-line: underline; }"), 1);
});
