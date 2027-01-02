// ---- The muted-text guard (design system role 7) --------------------------------
// Muted text is one style at the type scale's sizes: `text-muted` (14/20),
// `text-muted sm` (13/20), `text-muted xs` (12/16), `text-muted lg` (16/24,
// public-page intro lines only), in src/text.css
// (docs/design-system/components/MutedText.md). No other class sets muted text.
// This fails, naming the file:
//   - when a component or stylesheet uses one of the retired small classes again:
//     `muted-line`, `hint`, `rim-tquiet`, `td-quiet`, `mf-note`, `rs-note`, `ds-hint`,
//     and `lib-date` (moved onto text-muted in stage 2, December 2026);
//   - when a file uses `muted` (retired in stage 2; the baseline allows none);
//   - when a stylesheet other than text.css sets text to a grey
//     (`color: var(--text-secondary)` or `var(--text-tertiary)`) and isn't on the
//     component allow-list in mutedTextGuard.baseline.json, or sets it more often
//     than the list allows. The list names the component stylesheets whose own
//     parts are grey (a table's header, a field's label, a tab, a chip's count, a
//     tree row's icon, a dimmed row), each with its reason. Grey words anywhere
//     else use `text-muted` on the element, and a restyle of a shared component's
//     part belongs in that component's own stylesheet.
// Every count may only shrink, and every allow-list entry needs its reason.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL("..", import.meta.url)).replace(/\/$/, "");
const BASELINE = JSON.parse(readFileSync(new URL("./mutedTextGuard.baseline.json", import.meta.url), "utf8"));

export const RETIRED = ["muted-line", "hint", "rim-tquiet", "td-quiet", "mf-note", "rs-note", "ds-hint", "lib-date"];
export const RATCHETED = ["muted"];
const SHARED_SHEET = "text.css";

// Class strings: className="…", className={'…'}, className={`…`}, and the quoted
// parts of a className={cond ? "a" : "b"} expression.
const CLASS_ATTR = /className=(?:"([^"]*)"|\{((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)\})/g;
const QUOTED = /"([^"]*)"|'([^']*)'|`([^`]*)`/g;
const tokensOf = (s) => s.split(/[\s${}]+/).filter((t) => /^[a-z][\w-]*$/.test(t));

/** Every class token a JSX file's className attributes name (one entry per use). */
export function classTokens(text) {
  const out = [];
  for (const m of text.matchAll(CLASS_ATTR)) {
    if (m[1] != null) { out.push(...tokensOf(m[1])); continue; }
    out.push(...quotedTokens(m[2]));
  }
  return out;
}

// The class tokens in an expression's quoted strings; a template literal's ${…} parts are
// expressions, read the same way (`num ${a ? "lib-date" : ""}` gives num and lib-date).
function quotedTokens(expr) {
  const out = [];
  for (const q of expr.matchAll(QUOTED)) {
    if (q[3] == null) { out.push(...tokensOf(q[1] ?? q[2])); continue; }
    q[3].split(/\$\{([^}]*)\}/).forEach((part, i) => out.push(...(i % 2 ? quotedTokens(part) : tokensOf(part))));
  }
  return out;
}

/** How many grey text colour declarations (`color: var(--text-secondary)` or
 *  `var(--text-tertiary)`) a stylesheet has. */
export function greyColours(css) {
  return [...css.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/(?<![\w-])color\s*:\s*var\(--text-(?:secondary|tertiary)\)/g)].length;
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

/** Per-file counts now: {"muted": {file: n}, "secondary-colour": {file: n}}. */
export function countsNow() {
  const counts = Object.fromEntries([...RATCHETED, "secondary-colour"].map((k) => [k, {}]));
  for (const f of [...files(SRC, ".jsx"), ...files(SRC, ".js")]) {
    for (const t of classTokens(readFileSync(f, "utf8"))) {
      if (RATCHETED.includes(t)) counts[t][rel(f)] = (counts[t][rel(f)] || 0) + 1;
    }
  }
  for (const f of files(SRC, ".css")) {
    if (rel(f) === SHARED_SHEET || rel(f) === "tokens.css") continue;
    const n = greyColours(readFileSync(f, "utf8"));
    if (n) counts["secondary-colour"][rel(f)] = n;
  }
  return counts;
}

test("the guard reads class strings and colour declarations", () => {
  assert.deepEqual(classTokens('<p className="text-muted sm m-0">'), ["text-muted", "sm", "m-0"]);
  assert.deepEqual(classTokens('<span className={on ? "lib-date x" : "muted"}>'), ["lib-date", "x", "muted"]);
  assert.deepEqual(classTokens("<td className={`num ${a ? \"lib-date\" : \"\"}`}>"), ["num", "lib-date"]);
  assert.equal(greyColours(".a { color: var(--text-secondary); }\n/* color: var(--text-secondary) */\n.b { border-color: var(--text-secondary); }\n.c { color: var(--text-tertiary); }"), 2);
});

test("no component uses a retired muted-text class", () => {
  const over = [];
  for (const f of [...files(SRC, ".jsx"), ...files(SRC, ".js")]) {
    const got = classTokens(readFileSync(f, "utf8")).filter((t) => RETIRED.includes(t));
    if (got.length) over.push(`${rel(f)}: ${[...new Set(got)].join(", ")}`);
  }
  assert.deepEqual(over, [], "use text-muted (sm, xs, lg): docs/design-system/components/MutedText.md");
});

test("no stylesheet defines a retired muted-text class", () => {
  const over = [];
  const re = new RegExp(`\\.(${RETIRED.join("|")})(?![\\w-])`, "g");
  for (const f of files(SRC, ".css")) {
    const hits = [...readFileSync(f, "utf8").matchAll(re)].map((m) => m[0]);
    if (hits.length) over.push(`${rel(f)}: ${[...new Set(hits)].join(", ")}`);
  }
  assert.deepEqual(over, []);
});

test("only text.css sets the muted size modifiers on text-muted", () => {
  const over = [];
  for (const f of files(SRC, ".css")) {
    if (rel(f) === SHARED_SHEET) continue;
    const css = readFileSync(f, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    for (const m of css.matchAll(/([^{}]*\.text-muted[^{}]*)\{([^}]*)\}/g)) {
      if (/(?:^|;)\s*(?:font-size|line-height|font-weight)\s*:|(?:^|;)\s*color\s*:\s*var\(--text-(?:secondary|tertiary)\)/.test(m[2])) over.push(`${rel(f)}: ${m[1].trim()}`);
    }
  }
  assert.deepEqual(over, [], "a rule round text-muted carries layout only; pick the size with sm / xs / lg");
});

test("muted uses only shrink (mutedTextGuard.baseline.json)", () => {
  const now = countsNow().muted;
  const allowed = BASELINE.muted || {};
  const problems = [];
  for (const [f, n] of Object.entries(now)) {
    const a = allowed[f] || 0;
    if (n > a) problems.push(`${f}: ${n} uses of "muted" (allowed ${a}); use text-muted (sm, xs), MutedText.md`);
  }
  for (const [f, a] of Object.entries(allowed)) {
    const n = now[f] || 0;
    if (n < a) problems.push(`${f}: "muted" down to ${n} (from ${a}); lower mutedTextGuard.baseline.json to match`);
  }
  assert.deepEqual(problems, []);
});

test("grey text colours only in the component stylesheets on the allow-list", () => {
  const now = countsNow()["secondary-colour"];
  const allowed = BASELINE["secondary-colour"] || {};
  const problems = [];
  for (const [f, n] of Object.entries(now)) {
    const entry = allowed[f];
    if (!entry) { problems.push(`${f}: ${n} grey text colour rules; grey words use text-muted on the element (MutedText.md), a shared component's part is set in its own stylesheet`); continue; }
    if (n > entry.n) problems.push(`${f}: ${n} grey text colour rules (allowed ${entry.n}): ${entry.why}`);
  }
  for (const [f, entry] of Object.entries(allowed)) {
    if (!entry || typeof entry.why !== "string" || entry.why.trim().length < 10) problems.push(`${f}: an allow-list entry needs its reason`);
    const n = now[f] || 0;
    if (entry && n < entry.n) problems.push(`${f}: grey text colours down to ${n} (from ${entry.n}); lower mutedTextGuard.baseline.json to match`);
  }
  assert.deepEqual(problems, []);
});
