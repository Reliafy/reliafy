// ---- The form-field guard (design system role 1) --------------------------------
// Every form field is <Field> (label above, the control, help or error under it) with a
// shared control (TextInput, TextArea, Select, QuantityInput); a dense panel uses
// Field size="compact"; a number with a unit is QuantityInput
// (docs/design-system/components/Field.md, QuantityInput.md).
//
// This fails, naming the file:
//   - on any retired field family in a component's class strings (param-field, dist-field,
//     sg-field, rbd-cost-field, calc-row-label, ft-field, lsa-field, rsw-field, ds-field,
//     fcd-field), on a hand-made unit span (cov-unit, rbd-plan-with-suffix, xcn-unit) or
//     PercentField's old suffix (pct-input, pct-suffix);
//   - when a stylesheet defines one of them again;
//   - when a file gains a `login-field`, a raw <input> (not a checkbox, radio, file, hidden,
//     range or colour input: those have their own components or are fine) or a raw
//     <textarea> outside components/ui/. fieldGuard.baseline.json counts what's left per
//     file, for stage 2 to move onto Field; it may only shrink. When a file drops below its
//     count, lower the baseline: `UPDATE_FIELD_BASELINE=1 node --test src/components/fieldGuard.test.js`
//     rewrites it (review the diff: it must only go down).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL("..", import.meta.url)).replace(/\/$/, "");
const BASELINE_URL = new URL("./fieldGuard.baseline.json", import.meta.url);
const BASELINE = JSON.parse(readFileSync(BASELINE_URL, "utf8"));

export const RETIRED = [
  "param-field", "dist-field", "sg-field", "rbd-cost-field", "calc-row-label", "ft-field", "lsa-field",
  "rsw-field", "ds-field", "fcd-field", "cov-unit", "rbd-plan-with-suffix", "xcn-unit", "pct-input", "pct-suffix",
];

const CLASS_STRING = /className=\{?\s*(?:"([^"]*)"|`([^`]*)`|'([^']*)')/g;
// Any quoted piece holding a class name (a ternary's " param-field", a cls("…") call).
const QUOTED = /["'`]([^"'`\n]*)["'`]/g;

export function retiredUses(text) {
  const found = [];
  for (const m of text.matchAll(QUOTED)) {
    const tokens = m[1].split(/[\s${}]+/).filter(Boolean);
    for (const c of RETIRED) if (tokens.includes(c)) found.push(`${c}: ${m[0]}`);
  }
  return found;
}

const ALLOWED_INPUT = /\btype=\s*["'{]?\s*["'`]?(checkbox|radio|file|hidden|range|color)\b/;
// The counted kinds: login-field class uses, raw <input> and raw <textarea>.
export function counts(text) {
  let login = 0;
  for (const m of text.matchAll(CLASS_STRING)) {
    const tokens = (m[1] ?? m[2] ?? m[3] ?? "").split(/[\s${}]+/).filter(Boolean);
    if (tokens.includes("login-field")) login += 1;
  }
  let input = 0;
  for (const m of text.matchAll(/<input\b/g)) {
    const end = text.indexOf("/>", m.index);
    const tag = text.slice(m.index, end < 0 ? m.index + 400 : end);
    if (!ALLOWED_INPUT.test(tag)) input += 1;
  }
  const textarea = (text.match(/<textarea\b/g) || []).length;
  return { "login-field": login, input, textarea };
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
// The shared controls themselves render the raw elements.
const OWN = (name) => name.startsWith("components/ui/") || name === "components/Select.jsx";

test("no retired field family or hand-made unit span in a component", () => {
  const found = [];
  for (const f of files(SRC, ".jsx")) {
    const got = retiredUses(readFileSync(f, "utf8"));
    if (got.length) found.push(`${rel(f)}\n    ${got.join("\n    ")}`);
  }
  assert.deepEqual(found, [], "use <Field> (size=\"compact\" in a dense panel) and QuantityInput for a number with a unit");
});

const OLD_RULE = new RegExp(String.raw`\.(?:${RETIRED.join("|")})(?![\w-])`);

test("no stylesheet brings a retired field family back", () => {
  const found = [];
  for (const f of files(SRC, ".css")) {
    const css = readFileSync(f, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    for (const rule of css.split("}")) {
      const sel = rule.split("{")[0];
      if (rule.includes("{") && OLD_RULE.test(sel)) found.push(`${rel(f)}: ${sel.trim().slice(0, 120)}`);
    }
  }
  assert.deepEqual(found, []);
});

test("login-field, raw <input> and raw <textarea> only shrink (fieldGuard.baseline.json)", () => {
  const now = {};
  for (const f of files(SRC, ".jsx")) {
    const name = rel(f);
    if (OWN(name)) continue;
    const c = counts(readFileSync(f, "utf8"));
    for (const [k, v] of Object.entries(c)) if (v) (now[k] ||= {})[name] = v;
  }
  const over = [];
  const under = [];
  for (const kind of ["login-field", "input", "textarea"]) {
    const base = BASELINE[kind] || {};
    const cur = now[kind] || {};
    for (const name of new Set([...Object.keys(base), ...Object.keys(cur)])) {
      const allowed = base[name] || 0;
      const got = cur[name] || 0;
      if (got > allowed) over.push(`${name}: ${got} ${kind} (allowed ${allowed}); use <Field> with a shared control`);
      else if (got < allowed) under.push(`${name}: ${kind} down to ${got} from ${allowed}`);
    }
  }
  if (process.env.UPDATE_FIELD_BASELINE) {
    const sorted = (o = {}) => Object.fromEntries(Object.entries(o).sort(([a], [b]) => a.localeCompare(b)));
    const next = { ...BASELINE, "login-field": sorted(now["login-field"]), input: sorted(now.input), textarea: sorted(now.textarea) };
    writeFileSync(BASELINE_URL, `${JSON.stringify(next, null, 2)}\n`);
    return;
  }
  assert.deepEqual(over, []);
  assert.deepEqual(under, [], "lower fieldGuard.baseline.json (UPDATE_FIELD_BASELINE=1)");
});

test("the guard catches the old copies and lets the shared ones through", () => {
  assert.equal(retiredUses('<label className="param-field"><span>Shape</span></label>').length, 1);
  assert.equal(retiredUses('<label className="param-field rbd-cost-field">').length, 2);
  assert.equal(retiredUses('<span className="cov-unit">h</span>').length, 1);
  assert.equal(retiredUses('className={"x" + (on ? " sg-field" : "")}').length, 1);
  assert.equal(retiredUses('<Field label="Shape" size="compact">').length, 0);
  assert.equal(retiredUses('<div className="param-fields">').length, 0);
  assert.equal(retiredUses('<div className="ds-field-row">').length, 0);
  assert.deepEqual(counts('<input type="checkbox" /><input value={v} /><input\n  type="number" min="0" />'), { "login-field": 0, input: 2, textarea: 0 });
  assert.deepEqual(counts('<label className="login-field"><textarea rows={2} /></label>'), { "login-field": 1, input: 0, textarea: 1 });
  assert.deepEqual(counts('<input type="file" hidden /><input type="hidden" name="x" />'), { "login-field": 0, input: 0, textarea: 0 });
});
