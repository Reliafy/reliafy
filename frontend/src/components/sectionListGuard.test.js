// ---- The list-page guard (design system: SectionList) ---------------------------------
// A list's bar (the count, its filters, its search) is SectionToolbar, alone or inside
// SectionList, and its type filter is ListFilter (docs/design-system/components/ListPage.md).
// This fails, naming the file:
//   - when a component writes `tablebar`, `section-tablebar` or `section-type-filter` itself,
//     outside SectionToolbar.jsx (a hand-built bar: use SectionToolbar);
//   - when a stylesheet other than index.css (the bar's base rules) and SectionList.css styles
//     the bar, or gives it a page's own variant (`.my-page.tablebar`).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL("..", import.meta.url)).replace(/\/$/, "");

// The one file that writes the bar's classes.
const OWNER = "components/SectionToolbar.jsx";
// Files still to move onto SectionToolbar. May only shrink.
export const PENDING = [
  "views/MaintenanceFieldReports.jsx",
  "views/MaintenanceOrders.jsx",
  "views/MaintenancePackages.jsx",
];
const STYLESHEETS = ["index.css", "components/SectionList.css"];

function files(dir, ext, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = `${dir}/${entry.name}`;
    if (entry.isDirectory()) { if (entry.name !== "node_modules") files(p, ext, out); }
    else if (entry.name.endsWith(ext) && !entry.name.includes(".test.")) out.push(p);
  }
  return out;
}
const rel = (p) => p.slice(SRC.length + 1);
const BAR = /(?<![\w-])(tablebar|section-tablebar|section-type-filter)(?![\w-])/;

test("only SectionToolbar writes a list's bar", () => {
  const over = [];
  for (const f of [...files(SRC, ".jsx"), ...files(SRC, ".js")]) {
    const r = rel(f);
    if (r === OWNER || PENDING.includes(r)) continue;
    if (BAR.test(readFileSync(f, "utf8"))) over.push(r);
  }
  assert.deepEqual(over, [], "use SectionToolbar (and ListFilter) from components/SectionToolbar.jsx: docs/design-system/components/ListPage.md");
});

test("the pending list only holds files that still build a bar by hand", () => {
  const done = PENDING.filter((r) => !BAR.test(readFileSync(`${SRC}/${r}`, "utf8")));
  assert.deepEqual(done, [], "these are on SectionToolbar now: take them off PENDING");
});

test("only the list's own stylesheets style its bar, with no page variants", () => {
  const over = [];
  for (const f of files(SRC, ".css")) {
    const r = rel(f);
    const css = readFileSync(f, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    const selectors = [...css.matchAll(/([^{}]+)\{/g)].map((m) => m[1]).filter((s) => /\.(section-)?tablebar(?![\w-])/.test(s));
    if (!selectors.length) continue;
    if (!STYLESHEETS.includes(r)) { over.push(`${r}: styles the list bar`); continue; }
    const variant = selectors.filter((s) => /\.[\w-]+\.(section-)?tablebar(?![\w-])|\.(section-)?tablebar\.[\w-]+/.test(s));
    if (variant.length) over.push(`${r}: ${variant.map((s) => s.trim()).join(", ")}`);
  }
  assert.deepEqual(over, [], "the bar has one look: SectionList.css; a page sets its margin with SectionToolbar's className");
});
