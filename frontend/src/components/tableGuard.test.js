// ---- The table guard (design system role 3) ------------------------------------
// Every table is the one table look, taken from the Explorer's tree table:
// `table` (a record table), with `table-numbers`, `table-compact`,
// `table-sticky`, `table-pin`, a `num` or `lbl` column, `is-clickable` / `is-selected` /
// `is-highlighted` rows and `th-unit` (src/table.css,
// docs/design-system/components/Table.md).
// This fails, naming the file:
//   - when a component or stylesheet uses one of the retired base styles again:
//     `lib-table`, `calc-table`, `mini-table`, `ml-params`, `preview-table`, or
//     the old clickable row `lib-row`;
//   - when a new one-off table class appears (a `*-table` class anywhere, or any
//     class of its own on a <table>), or one already there spreads to more files.
// tableGuard.baseline.json counts the one-off classes left for the next stage,
// class by class (the files each is used in); it may only shrink. Moving a table
// onto the shared classes lowers its count: lower the baseline to match.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL("..", import.meta.url)).replace(/\/$/, "");
const BASELINE = JSON.parse(readFileSync(new URL("./tableGuard.baseline.json", import.meta.url), "utf8"));

export const RETIRED = ["lib-table", "calc-table", "mini-table", "ml-params", "preview-table", "lib-row"];
// The shared classes (table.css), and names that end in -table (or sit on a <table>) but aren't a
// table style: `fm-matrix` is the FME(C)A criticality matrix, a heat map of toned squares drawn
// in table markup for its row and column headings, not a list or a table of figures.
const SHARED = new Set(["table", "table-numbers", "table-compact", "table-sticky", "table-pin", "table-scroll", "num", "lbl"]);
const NOT_A_TABLE = new Set(["tp-table", "mf-joint-risk-table", "fm-matrix"]);
// Layout utilities (utilities.css: mt-3, w-full…) on a <table> aren't a table style.
const UTILITIES = new Set([...readFileSync(new URL("../utilities.css", import.meta.url), "utf8").matchAll(/^\.([a-z][\w-]*)/gm)].map((m) => m[1]));

const CLASS_STRING = /className=\{?\s*(?:"([^"]*)"|`([^`]*)`|'([^']*)')/g;
const TABLE_TAG = /<table\b([^>]*)>/g;
const tokensOf = (s) => s.split(/[\s${}]+/).filter((t) => /^[a-z][\w-]*$/.test(t));

/** The retired classes a JSX file uses. */
export function retiredIn(text) {
  const found = [];
  for (const m of text.matchAll(CLASS_STRING)) {
    for (const t of tokensOf(m[1] ?? m[2] ?? m[3] ?? "")) if (RETIRED.includes(t)) found.push(`${t}: ${m[0]}`);
  }
  return found;
}

/** The one-off table classes a JSX file uses: any `*-table` class, and a <table>'s own classes. */
export function oneOffsIn(text) {
  const found = new Set();
  for (const m of text.matchAll(CLASS_STRING)) {
    for (const t of tokensOf(m[1] ?? m[2] ?? m[3] ?? "")) {
      if (/-table$/.test(t) && !t.startsWith("table-") && !NOT_A_TABLE.has(t)) found.add(t);
    }
  }
  for (const m of text.matchAll(TABLE_TAG)) {
    const c = m[1].match(/className=\{?\s*["'`]([^"'`]*)/);
    for (const t of tokensOf(c ? c[1] : "")) if (!SHARED.has(t) && !UTILITIES.has(t) && !NOT_A_TABLE.has(t)) found.add(t);
  }
  return found;
}

function files(dir, ext, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = `${dir}/${entry.name}`;
    if (entry.isDirectory()) { if (entry.name !== "node_modules") files(p, ext, out); }
    else if (entry.name.endsWith(ext) && !entry.name.includes(".test.")) out.push(p);
  }
  return out;
}
const rel = (p) => p.slice(SRC.length + 1);

test("the guard reads class strings and <table> tags", () => {
  assert.equal(retiredIn('<table className="lib-table x">').length, 1);
  assert.equal(retiredIn('<tr className={"lib-row" + (on ? " is-selected" : "")}>').length, 1);
  assert.deepEqual(retiredIn('<table className="table table-numbers">'), []);
  assert.deepEqual([...oneOffsIn('<table className="table rbd-costs-table">')], ["rbd-costs-table"]);
  assert.deepEqual([...oneOffsIn('<table className="table table-compact joint-risk">')], ["joint-risk"]);
  assert.deepEqual([...oneOffsIn('<div className="table-pane-head"><table className="table num">')], []);
});

test("no component uses a retired table style", () => {
  const over = [];
  for (const f of files(SRC, ".jsx")) {
    const got = retiredIn(readFileSync(f, "utf8"));
    if (got.length) over.push(`${rel(f)}:\n    ${got.join("\n    ")}`);
  }
  assert.deepEqual(over, [], "use the shared table classes (src/table.css, docs/design-system/components/Table.md)");
});

test("no stylesheet defines a retired table style", () => {
  const over = [];
  const re = new RegExp(`\\.(${RETIRED.join("|")})(?![\\w-])`, "g");
  for (const f of files(SRC, ".css")) {
    const hits = [...readFileSync(f, "utf8").matchAll(re)].map((m) => m[0]);
    if (hits.length) over.push(`${rel(f)}: ${[...new Set(hits)].join(", ")}`);
  }
  assert.deepEqual(over, []);
});

test("one-off table classes only shrink (tableGuard.baseline.json)", () => {
  const where = {};
  for (const f of files(SRC, ".jsx")) {
    for (const c of oneOffsIn(readFileSync(f, "utf8"))) (where[c] ||= []).push(rel(f));
  }
  const problems = [];
  for (const [c, fs] of Object.entries(where)) {
    const allowed = BASELINE.classes[c] || 0;
    if (fs.length > allowed) {
      problems.push(allowed
        ? `${c}: in ${fs.length} files (allowed ${allowed}): ${fs.join(", ")}`
        : `${c}: a new one-off table class (${fs.join(", ")}); use the shared classes, Table.md`);
    }
  }
  for (const [c, n] of Object.entries(BASELINE.classes)) {
    const got = (where[c] || []).length;
    if (got < n) problems.push(`${c}: down to ${got} files; lower tableGuard.baseline.json to match`);
  }
  assert.deepEqual(problems, []);
});
