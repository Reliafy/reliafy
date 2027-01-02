// ---- The list-page guard (design system: SectionList) ---------------------------------
// A list's bar (the count, its filters, its search) is SectionToolbar, alone or inside
// SectionList, and its type filter is ListFilter (docs/design-system/components/ListPage.md).
// This fails, naming the file:
//   - when a component writes `tablebar`, `section-tablebar` or `section-type-filter` itself,
//     outside SectionToolbar.jsx (a hand-built bar: use SectionToolbar);
//   - when a stylesheet other than the shared ones that hold the bar's base rules (styles/, listed below) and SectionList.css styles
//     the bar, or gives it a page's own variant (`.my-page.tablebar`);
//   - when a page with a SectionHeader (a list page) puts a <table> (or a SectionList) inside a Panel: a list's table
//     sits on the page, and a second list is a Section after the first (ListPage.md). It looks in
//     the page's file and in the components it imports straight from a relative .jsx, and counts a
//     local wrapper that renders <Panel …>{children}</Panel> as a Panel too.
import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL("..", import.meta.url)).replace(/\/$/, "");

// The one file that writes the bar's classes.
const OWNER = "components/SectionToolbar.jsx";
// Files still to move onto SectionToolbar. May only shrink.
export const PENDING = [];
const STYLESHEETS = ["styles/forms.css", "styles/library.css", "components/SectionList.css"];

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

// The lines in a file's text where a <table> sits inside a Panel (or a local wrapper of one).
const stripJs = (t) => t.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
export function tablesInPanels(text) {
  const t = stripJs(text);
  const wrappers = ["Panel"];
  for (const m of t.matchAll(/function\s+([A-Z]\w*)\s*\(\s*\{[^}]*\bchildren\b[^}]*\}\s*\)\s*\{([\s\S]*?)\n\}/g)) {
    if (/<Panel\b(?![.\w])/.test(m[2]) && /\{children\}/.test(m[2])) wrappers.push(m[1]);
  }
  const hits = [];
  for (const name of wrappers) {
    const open = new RegExp(`<${name}\\b(?![.\\w])`, "g");
    let m;
    while ((m = open.exec(t))) {
      const end = t.indexOf(`</${name}>`, m.index);
      if (end > 0 && /<(table|SectionList)\b/.test(t.slice(m.index, end))) hits.push(t.slice(0, m.index).split("\n").length);
    }
  }
  return hits;
}

test("no <table> inside a Panel on a SectionHeader page: the list sits on the page", () => {
  const over = [];
  for (const f of files(SRC, ".jsx")) {
    const text = readFileSync(f, "utf8");
    if (!/<SectionHeader\b/.test(text)) continue;
    const own = tablesInPanels(text);
    if (own.length) over.push(`${rel(f)}: line ${own.join(", ")}`);
    for (const m of text.matchAll(/^import\s+[\w{}\s,*]+\s+from\s+"(\.[^"]+\.jsx)"/gm)) {
      const p = resolve(dirname(f), m[1]);
      if (!existsSync(p)) continue;
      const hits = tablesInPanels(readFileSync(p, "utf8"));
      if (hits.length) over.push(`${rel(f)} → ${rel(p)}: line ${hits.join(", ")}`);
    }
  }
  assert.deepEqual([...new Set(over)], [], "a list's table goes on the page; a second list is a Section after the first (ListPage.md)");
});

test("the table-in-Panel check sees a Panel and a local wrapper of one", () => {
  assert.deepEqual(tablesInPanels('<Panel title="x">\n<table className="table" />\n</Panel>'), [1]);
  assert.deepEqual(tablesInPanels('function Frame({ title, children }) {\n  return <Panel title={title}>{children}</Panel>;\n}\n<Frame title="y">\n  <table />\n</Frame>'), [4]);
  assert.deepEqual(tablesInPanels('<Panel.Section title="x" />\n<Section title="y"><table /></Section>'), []);
  assert.deepEqual(tablesInPanels('<Panel title="x"><p /></Panel>\n<table />'), []);
  assert.deepEqual(tablesInPanels('<Panel title="x">\n  <SectionList rows={rows} />\n</Panel>'), [1]);
});
