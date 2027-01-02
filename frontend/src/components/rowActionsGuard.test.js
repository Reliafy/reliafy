// ---- The row actions guard (design system role 10) ----------------------------
// A list row's actions are one ⋯ menu: `RowActions` (a table row's last cell) or
// `RowMore` (a list item or a tree row), both in components/LibRows.jsx and both
// the shared row menu (MoreMenu → RowMenu). Open or Edit… first, the row's own
// actions, then the one destructive item (Delete…, Remove…, Revoke…) last, in
// red, after a line, asking first through useConfirm. A double-click, or Enter
// on the focused row, opens it (`rowOpenProps` in rowLinks.js). The ⋯ is named
// "Actions for <row name>". See docs/design-system/components/ContextMenu.md
// ("On a list row") and consolidation.md, role 10.
//
// The one exception (Derryn, 2 Dec 2026): a chip or a line whose single job is
// to go keeps its ✕, a picked item in a picker, or a line of a form being typed
// in (a part in a parts list, a phase, a shift). That ✕ is a button whose text
// is only "×" or "✕" (or an icon), named "Remove <what>".
//
// This fails, naming the file:
//   - on the retired icon buttons `act del` (and `.act.del` in a stylesheet);
//   - on an inline Edit, Remove, Delete, Rename, Duplicate, Revoke or Unlink
//     button inside a table row or a list item, past rowActionsGuard.baseline.json
//     (which may only shrink).
//
// How an inline row button is found (a heuristic, read with the baseline):
//   1. a <button …> or <Button …> whose visible text, with the JSX expressions and
//      tags taken out, is one of those words (any case, "…" allowed), or an
//      icon-only one whose aria-label or title starts with Edit or Delete (a pencil
//      or a bin); a "×"/"✕" button is the exception above and passes;
//   2. that sits inside a row: more <tr> than </tr>, or more <li> than </li>, opened
//      before it in the file (the JSX of a .map() over rows, usually).
// A toolbar above a table, a detail panel's own buttons, and a line of a form
// that isn't a <tr> or <li> aren't rows, so they aren't counted. Buttons the
// heuristic finds that aren't a row's actions go in the baseline's `notRows`,
// with why; `counts` holds what's left to move, with a reason each.
// Lower the counts after moving one:
//   UPDATE_ROW_ACTIONS_BASELINE=1 node --test src/components/rowActionsGuard.test.js
// (review the diff: they must only go down).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL("..", import.meta.url)).replace(/\/$/, "");
const BASELINE_URL = new URL("./rowActionsGuard.baseline.json", import.meta.url);
const BASELINE = JSON.parse(readFileSync(BASELINE_URL, "utf8"));

function files(dir, ext, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = `${dir}/${entry.name}`;
    if (entry.isDirectory()) { if (entry.name !== "node_modules") files(p, ext, out); }
    else if (entry.name.endsWith(ext) && !entry.name.includes(".test.")) out.push(p);
  }
  return out;
}
const rel = (p) => p.slice(SRC.length + 1);

// The retired icon buttons, in a component or a stylesheet.
const ACT_DEL = /\bact\s+del\b|\.act\.del\b|\bact-del\b/;
export function actDel(text) {
  return ACT_DEL.test(text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, ""));
}

// The end of a JSX opening tag that starts at `from` ("<button"): the ">" that
// isn't inside {…} or a string.
function tagEnd(text, from) {
  let depth = 0;
  let quote = null;
  for (let i = from; i < text.length; i += 1) {
    const ch = text[i];
    if (quote) { if (ch === quote) quote = null; continue; }
    if (ch === '"' || ch === "'" || ch === "`") { if (depth > 0 || ch !== "`") quote = ch; continue; }
    if (ch === "{") depth += 1;
    else if (ch === "}") depth -= 1;
    else if (ch === ">" && depth === 0) return i;
  }
  return -1;
}

const WORDS = /^(?:edit|remove|delete|rename|duplicate|revoke|unlink)(?:…|\.\.\.)?$/i;
const ICON_LABEL = /\b(?:aria-label|title)=\{?["'`](?:Edit|Delete)\b/;
const CROSS = /^[×✕]$/;

// The text with its tags taken out, again until none is left: taking one out can join the ends of another.
function withoutTags(text) {
  const out = text.replace(/<[^>]*>/g, "");
  return out === text ? out : withoutTags(out);
}

// The inline row buttons in a file's text: [{line, label}].
export function inlineRowButtons(text) {
  const found = [];
  const open = /<(button|Button)\b/g;
  let m;
  while ((m = open.exec(text))) {
    const end = tagEnd(text, m.index);
    if (end < 0) break;
    const attrs = text.slice(m.index, end);
    if (attrs.endsWith("/")) continue;
    const close = text.indexOf(`</${m[1]}>`, end);
    if (close < 0) continue;
    const inner = text.slice(end + 1, close);
    const visible = withoutTags(inner.replace(/\{[^{}]*\}/g, "")).replace(/\s+/g, " ").trim();
    const hit = WORDS.test(visible) || (!visible && ICON_LABEL.test(attrs));
    if (!hit || CROSS.test(visible)) continue;
    const before = text.slice(0, m.index);
    const count = (re) => (before.match(re) || []).length;
    const inRow = count(/<tr\b/g) > count(/<\/tr>/g) || count(/<li\b/g) > count(/<\/li>/g);
    if (!inRow) continue;
    found.push({ line: before.split("\n").length, label: visible || (attrs.match(ICON_LABEL) || [""])[0] });
  }
  return found;
}

test("every baseline entry says why", () => {
  for (const [f, entry] of Object.entries(BASELINE.counts)) {
    assert.ok(Number.isInteger(entry.count) && entry.count > 0, `${f}: a count`);
    assert.ok(entry.why && entry.why.length > 20, `${f}: why it's left`);
  }
  for (const [key, why] of Object.entries(BASELINE.notRows)) assert.ok(why && key.includes(":"), key);
});

test("no `act del` icon buttons: a row's delete is the last item of its ⋯ menu", () => {
  const found = [];
  for (const f of files(SRC, ".jsx").concat(files(SRC, ".css"))) {
    if (actDel(readFileSync(f, "utf8"))) found.push(rel(f));
  }
  assert.deepEqual(found, [], "use RowActions / RowMore (components/LibRows.jsx)");
});

test("no new inline Edit / Remove / Delete button in a row: use the row's ⋯ (RowActions, RowMore)", () => {
  const over = [];
  const counts = {};
  for (const f of files(SRC, ".jsx")) {
    const name = rel(f);
    const got = inlineRowButtons(readFileSync(f, "utf8")).filter((b) => !BASELINE.notRows[`${name}:${b.label}`]);
    if (got.length) counts[name] = got.length;
    const limit = BASELINE.counts[name]?.count || 0;
    const where = got.map((b) => `line ${b.line} "${b.label}"`).join(", ");
    if (got.length > limit) over.push(`${name}: ${got.length} (allowed ${limit}): ${where}`);
    else if (got.length < limit && !process.env.UPDATE_ROW_ACTIONS_BASELINE) {
      over.push(`${name}: down to ${got.length}; lower rowActionsGuard.baseline.json to match`);
    }
  }
  for (const f of Object.keys(BASELINE.counts)) {
    if (!counts[f] && !process.env.UPDATE_ROW_ACTIONS_BASELINE) over.push(`${f}: down to 0; take it out of rowActionsGuard.baseline.json`);
  }
  if (process.env.UPDATE_ROW_ACTIONS_BASELINE) {
    const next = { ...BASELINE, counts: {} };
    for (const [f, entry] of Object.entries(BASELINE.counts)) {
      if (counts[f]) next.counts[f] = { ...entry, count: Math.min(counts[f], entry.count) };
    }
    writeFileSync(BASELINE_URL, `${JSON.stringify(next, null, 2)}\n`);
    return;
  }
  assert.deepEqual(over, [], "move the row's actions into its ⋯ menu (RowActions, RowMore in components/LibRows.jsx)");
});

test("the guard catches inline row buttons and lets the ⋯ and the ✕ through", () => {
  const row = (cell) => `{rows.map((r) => (\n  <tr key={r.id}>\n    <td>{r.name}</td>\n    ${cell}\n  </tr>\n))}`;
  assert.equal(inlineRowButtons(row('<td><Button variant="link" size="sm" onClick={() => edit(r)}>Edit</Button></td>')).length, 1);
  assert.equal(inlineRowButtons(row('<td><button className="secondary" onClick={() => go(r)}>\n  Delete…\n</button></td>')).length, 1);
  assert.equal(inlineRowButtons(row('<td><button title="Delete item" onClick={() => del(r)}><TrashIcon /></button></td>')).length, 1);
  assert.equal(inlineRowButtons(row('<td><Button variant="link" size="sm" onClick={() => a > b && x()}>remove</Button></td>')).length, 1);
  assert.equal(inlineRowButtons(`<ul>{xs.map((x) => <li key={x}>{x} <button onClick={() => rm(x)}>Remove</button></li>)}</ul>`).length, 1);
  // The shared ⋯, a ✕ (a picked item, a form's line), a row's purpose, and a toolbar above the table.
  assert.equal(inlineRowButtons(row("<RowActions name={r.name} onDelete={() => del(r)} />")).length, 0);
  assert.equal(inlineRowButtons(row('<td><button className="ghost sm" aria-label={`Remove ${r.name}`} onClick={() => rm(r)}>×</button></td>')).length, 0);
  assert.equal(inlineRowButtons(row('<td><button onClick={() => use(r)}>Use</button></td>')).length, 0);
  assert.equal(inlineRowButtons('<div className="toolbar"><button onClick={edit}>Edit</button></div>\n<table><tbody><tr><td /></tr></tbody></table>').length, 0);
  assert.ok(actDel('<button className="act del" />'));
  assert.ok(actDel(".lib-acts .act.del:hover { color: red; }"));
  assert.ok(!actDel('<button className="act act-open" />'));
});
