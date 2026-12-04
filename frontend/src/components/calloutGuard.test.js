// ---- The callout guard (design system role 2) ---------------------------------
// An error, warning or note inside a page is a <Callout tone="danger|warning|info">
// (a box) or an <InlineError> (one line of text) from components/ui/Callout.jsx;
// a failed load is <LoadFailed>; a field's error is Field's `error`
// (docs/design-system/components/Callout.md).
// This fails, naming the file, when a component writes its own:
//   - `card error` or a bare `error` class (the old red box, often without
//     role="alert", often a load error), or a hand-built `card load-failed`;
//   - the old warning boxes `calc-warn`, `detail-note warn`, `xcn-warning`,
//     `rbd-sched-warn`, `muted-line warn`;
//   - the old text-only error classes `combo-err`, `confirm-error`,
//     `rbd-…-error(s)`, `is-error`, `lp-error`, `td-error`, `rc-error`,
//     `chat-error`, `error-text`;
// and when a stylesheet defines one of them again.
// calloutGuard.baseline.json lists what's left per file, each with its reason
// under "reasons"; it may only shrink.
// Not matched: a status line whose tone class is set at run time
// (`tt-msg ${tone}`, `fr-msg`, `rsw-msg`, `rw-msg`: red words, no box), and
// `field-error` (InlineError's own class, and Field's).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL("..", import.meta.url)).replace(/\/$/, "");
const BASELINE = JSON.parse(readFileSync(new URL("./calloutGuard.baseline.json", import.meta.url), "utf8"));

const OLD_CLASSES = [
  "calc-warn", "xcn-warning", "rbd-sched-warn", "combo-err", "confirm-error", "is-error",
  "lp-error", "td-error", "rc-error", "chat-error", "error-text",
];
const OLD_PAIRS = [["card", "error"], ["detail-note", "warn"], ["muted-line", "warn"], ["card", "load-failed"]];

// The class strings in a file: className="…", className={"…"}, className={`…`} and
// any "… error" / " error" piece added to one.
const CLASS_STRING = /className=\{?\s*(?:"([^"]*)"|`([^`]*)`|'([^']*)')/g;
const ADDED_ERROR = /(?:\?|\+)\s*["'`]\s?error\s?["'`]/g; // cond ? " error" : "", or + " error"

export function offences(text, file = "") {
  const found = [];
  for (const m of text.matchAll(CLASS_STRING)) {
    const tokens = (m[1] ?? m[2] ?? m[3] ?? "").split(/[\s${}]+/).filter(Boolean);
    // A page <Card className="…"> draws the card class itself (components/ui/Card.jsx).
    const tag = text.slice(text.lastIndexOf("<", m.index), m.index);
    if (/^<Card\b/.test(tag) && !/size="inner"/.test(tag)) tokens.push("card");
    const has = (t) => tokens.includes(t);
    if (has("error") && !has("card")) found.push(`error class: ${m[0]}`);
    for (const c of OLD_CLASSES) if (has(c)) found.push(`${c}: ${m[0]}`);
    if (tokens.some((t) => /^rbd-[\w-]*-errors?$/.test(t))) found.push(`rbd error class: ${m[0]}`);
    for (const [a, b] of OLD_PAIRS) {
      if (has(a) && has(b) && !(b === "load-failed" && file.endsWith("components/LoadFailed.jsx"))) found.push(`${a} ${b}: ${m[0]}`);
    }
  }
  for (const m of text.matchAll(ADDED_ERROR)) found.push(`added error class: ${m[0]}`);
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

test("every file the baseline names has its reason", () => {
  const missing = Object.keys(BASELINE.jsx).filter((f) => !BASELINE.reasons?.[f]);
  assert.deepEqual(missing, []);
});

test("no hand-built error box or line: each is Callout, InlineError or LoadFailed", () => {
  const over = [];
  for (const f of files(SRC, ".jsx")) {
    const name = rel(f);
    const got = offences(readFileSync(f, "utf8"), name);
    const allowed = BASELINE.jsx[name] || 0;
    if (got.length > allowed) over.push(`${name}: ${got.length} (allowed ${allowed})\n    ${got.join("\n    ")}`);
    else if (got.length < allowed) over.push(`${name}: down to ${got.length}; lower calloutGuard.baseline.json to match`);
  }
  assert.deepEqual(over, [], "use <Callout tone=…>, <InlineError> or <LoadFailed> (components/ui/Callout.jsx)");
});

// A rule for one of the old classes, in any stylesheet.
const OLD_RULE = new RegExp(
  String.raw`(?:^|[\s,>+~}])(?:\.error(?![\w-])|\.card\.error|\.detail-note\.warn|\.muted-line\.warn|\.rbd-[\w-]*-errors?(?![\w-])|\.(?:${OLD_CLASSES.join("|")})(?![\w-]))[^{]*\{`,
  "gm",
);
// Compound tone classes set at run time: red words, no box (see the head of this file).
const TONE_RULES = /^\.(?:tt-msg|fr-msg|rsw-msg|rw-msg)\.error\b/;

test("no stylesheet brings the old classes back", () => {
  const found = [];
  for (const f of files(SRC, ".css")) {
    const css = readFileSync(f, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    for (const line of css.split("\n")) {
      if (TONE_RULES.test(line.trim())) continue;
      for (const m of `${line}\n`.matchAll(OLD_RULE)) {
        const key = `${rel(f)}: ${m[0].trim()}`;
        if (!(BASELINE.css || []).some((k) => key.startsWith(k))) found.push(key);
      }
    }
  }
  assert.deepEqual(found, []);
});

test("the guard catches the old copies and lets the shared ones through", () => {
  assert.equal(offences('<div className="card error">{error}</div>').length, 1);
  assert.equal(offences('<p className="error mt-2">{e}</p>').length, 1);
  assert.equal(offences('<p className="calc-warn">{w}</p>').length, 1);
  assert.equal(offences('<p className="muted-line warn">{w}</p>').length, 1);
  assert.equal(offences('<ul className="rbd-costs-errors" />').length, 1);
  assert.equal(offences('<span className="combo-err">{e}</span>').length, 1);
  assert.equal(offences('<p className={"decision-why" + (failed ? " error" : "")} />').length, 1);
  assert.equal(offences('<div className={"card load-failed" + (x ? " error" : "")} />').length, 2);
  assert.equal(offences('case "error": push(e); break;').length, 0);
  assert.equal(offences('<Callout tone="danger">{error}</Callout>').length, 0);
  assert.equal(offences('<p className="field-error" role="alert">{e}</p>').length, 0);
  assert.equal(offences('<div className="card error-boundary" />').length, 0);
  assert.equal(offences('<Card className="load-failed" role="alert" />').length, 1);
  assert.equal(offences('<span className={`fr-msg ${message.tone}`} />').length, 0);
  assert.equal(offences('<div className={"card load-failed"} />', "components/LoadFailed.jsx").length, 0);
});
