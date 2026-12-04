// ---- The reason guard (design system: Reason, ColumnTip, README "Tooltips") ------------
// A hover title never reaches a phone or a keyboard, so it is never the only place words
// that matter live:
//   - a greyed control says why on the page: a Reason (or Button's `reason`) beside or
//     under it, a menu item's own reason line, or a footer note like FormModal's `missing`;
//   - a column heading's help is a ColumnTip ("?") after the heading's words.
// `title` stays for the full value of truncated text and on icon-only buttons beside their
// aria-label. This counts, per file, the tags that carry both `disabled` and `title`
// (except icon-only ones, which have an aria-label) and the <th>s with a `title`, and
// fails when a file has more than reasonGuard.baseline.json allows. The counts may only
// shrink: lower the baseline when you take one out.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL("..", import.meta.url)).replace(/\/$/, "");
const BASELINE = JSON.parse(readFileSync(new URL("./reasonGuard.baseline.json", import.meta.url), "utf8"));

function files(dir, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = `${dir}/${entry.name}`;
    if (entry.isDirectory()) { if (entry.name !== "node_modules") files(p, out); }
    else if (entry.name.endsWith(".jsx") && !entry.name.includes(".test.")) out.push(p);
  }
  return out;
}
const rel = (p) => p.slice(SRC.length + 1);

// Each JSX opening tag as [name, its attributes with every {…} emptied], so only the
// tag's own attributes are seen (a nested tag inside an attribute is found on its own).
export function openingTags(text) {
  const out = [];
  const re = /<([A-Za-z][\w.]*)(?=[\s/>])/g;
  let m;
  while ((m = re.exec(text))) {
    if (/[\w)\]]\s*$/.test(text.slice(Math.max(0, m.index - 2), m.index)) && !/\s$/.test(text[m.index - 1] || "")) continue;
    let i = m.index + m[0].length, depth = 0, quote = null, own = "";
    for (; i < text.length; i++) {
      const c = text[i];
      if (quote) { if (c === "\\") { i++; continue; } if (c === quote) quote = null; if (!depth) own += c; continue; }
      if (c === '"' || c === "'" || (c === "`" && depth)) { quote = c; if (!depth) own += c; continue; }
      if (c === "{") { depth++; if (depth === 1) own += "{"; continue; }
      if (c === "}") { depth--; if (!depth) own += "}"; continue; }
      if (!depth && c === ">") break;
      if (!depth) own += c;
    }
    out.push([m[1], own]);
  }
  return out;
}

export function counts(text) {
  let disabledTitles = 0, headingTitles = 0;
  for (const [name, attrs] of openingTags(text)) {
    const has = (a) => new RegExp(`(?:^|\\s)${a}(?=[\\s=/]|$)`).test(attrs);
    if (!has("title")) continue;
    if (name === "th") headingTitles++;
    // Icon-only buttons are named: an aria-label, or IconButton's required `label`.
    const named = has("aria-label") || (name === "IconButton" && has("label"));
    if (has("disabled") && !/(?:^|\s)disabled=\{false\}/.test(attrs) && !named) disabledTitles++;
  }
  return { disabledTitles, headingTitles };
}

test("reasons and column help aren't hover-only (reasonGuard.baseline.json)", () => {
  const over = [];
  const seen = new Set();
  for (const f of files(SRC)) {
    const name = rel(f);
    const got = counts(readFileSync(f, "utf8"));
    for (const [key, what, fix] of [
      ["disabledTitles", "greyed controls with a hover title", "say why beside it: <Reason> or Button's `reason`"],
      ["headingTitles", "column headings with a hover title", "put the help in a <ColumnTip>"],
    ]) {
      const allowed = BASELINE[key][name] || 0;
      if (allowed) seen.add(`${key}:${name}`);
      if (got[key] > allowed) over.push(`${name}: ${got[key]} ${what} (allowed ${allowed}); ${fix}`);
      else if (got[key] < allowed) over.push(`${name}: down to ${got[key]} ${what}; lower reasonGuard.baseline.json to match`);
    }
  }
  for (const key of ["disabledTitles", "headingTitles"]) {
    for (const name of Object.keys(BASELINE[key])) {
      if (!seen.has(`${key}:${name}`)) over.push(`${name}: gone; remove it from reasonGuard.baseline.json (${key})`);
    }
  }
  assert.deepEqual(over, []);
});

test("the tag reader sees a tag's own attributes only", () => {
  const c = counts(`<button disabled={x} title="Why">A</button>
    <button disabled aria-label="Undo" title="Undo">↶</button>
    <IconButton disabled label="Fold" title="Fold (Ctrl+\\)">«</IconButton>
    <Checkbox label={<span title="t">a</span>} disabled={y} />
    <th title="Full name">Abbr</th>
    <th>Plain</th>`);
  assert.deepEqual(c, { disabledTitles: 1, headingTitles: 1 });
});
