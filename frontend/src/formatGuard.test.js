// ---- The number-formatting guard (design system role 6) ----------------------
// Every number a person reads goes through format.js, in its one locale, and
// every bound's level comes from levels.js (docs/design-system/components/format.md).
// This fails, naming the file, when a file has more of these than
// formatGuard.baseline.json allows:
//   - toLocaleString      `.toLocaleString(` on a number: bare (the browser's
//                         language: a German browser shows "1.234" for 1,234)
//                         or with a locale of its own ("en-AU", "en-GB", "en-US").
//                         Dates are kept out by dates.test.js, so every call
//                         left here is a number;
//   - Intl.NumberFormat   a number format of its own outside format.js;
//   - toPrecision         `.toPrecision(` outside format.js;
//   - toFixed             `.toFixed(` outside format.js: hand-rounded decimals
//                         (formatDecimals, formatPercentDecimals, formatChanceSig
//                         instead). What's left in the baseline is machine text
//                         (SVG path coordinates, a number handed on, not shown);
//   - typed level         a hand-typed "90%" beside "one-sided" / "two-sided"
//                         (use formatBound, or LEVEL_TEXT / levelPct).
// Comment lines are skipped. The baseline holds what was there when the guard
// came in (December 2026); it may only shrink. When a file gets fewer, lower its
// count in the same PR, or run
//   UPDATE_FORMAT_BASELINE=1 node --test src/formatGuard.test.js
// which rewrites it, refusing to raise any count or add a file.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const SRC = fileURLToPath(new URL(".", import.meta.url));
const BASELINE_PATH = fileURLToPath(new URL("./formatGuard.baseline.json", import.meta.url));

// The helpers themselves.
const EXEMPT = new Set(["format.js"]);

const RULES = {
  toLocaleString: /\.toLocaleString\(/g,
  "Intl.NumberFormat": /\bIntl\s*\.\s*NumberFormat\b/g,
  toPrecision: /\.toPrecision\(/g,
  toFixed: /\.toFixed\(/g,
  "typed level": /\b90\s*%[\s,·)]*(?:one|two)[- ]sided/gi,
};

// Lines that are only a comment ("// …", " * …", "/* …"), blanked so their text isn't counted.
const COMMENT_LINE = /^\s*(\/\/|\/\*|\*)/;
const code = (text) => text.split("\n").map((l) => (COMMENT_LINE.test(l) ? "" : l)).join("\n");

export function offences(text) {
  const src = code(text);
  const out = {};
  for (const [rule, re] of Object.entries(RULES)) {
    const n = [...src.matchAll(re)].length;
    if (n) out[rule] = n;
  }
  return out;
}

// A count from a {file: {rule: n}} table; own keys only ("toLocaleString" is also on every object).
const countOf = (table, file, rule) => {
  const row = Object.hasOwn(table, file) ? table[file] : null;
  return row && Object.hasOwn(row, rule) ? row[rule] : 0;
};

function sources(dir = SRC, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = `${dir}${entry.name}`;
    if (entry.isDirectory()) sources(`${path}/`, out);
    else if (/\.(js|jsx)$/.test(entry.name) && !/\.test\.js$/.test(entry.name)) out.push(path);
  }
  return out.sort();
}

function counts() {
  const all = {};
  for (const path of sources()) {
    const file = path.slice(SRC.length);
    if (EXEMPT.has(file)) continue;
    const found = offences(readFileSync(path, "utf8"));
    if (Object.keys(found).length) all[file] = found;
  }
  return all;
}

test("the guard counts number formatting of its own, and leaves format.js's own calls and comments alone", () => {
  assert.deepEqual(offences("n.toLocaleString()"), { toLocaleString: 1 });
  assert.deepEqual(offences('`${n.toLocaleString("en-AU")} of ${m.toLocaleString("en-US", { maximumFractionDigits: 2 })}`'), { toLocaleString: 2 });
  assert.deepEqual(offences("Number(v.toPrecision(4))"), { toPrecision: 1 });
  assert.deepEqual(offences("`${(v * 100).toFixed(2)}%`"), { toFixed: 1 });
  assert.deepEqual(offences('new Intl.NumberFormat("en-GB").format(n)'), { "Intl.NumberFormat": 1 });
  assert.deepEqual(offences('`≥ ${lo} · 90% one-sided`'), { "typed level": 1 });
  assert.deepEqual(offences('"(at least 0.87, 90% one-sided)" + "(90% two-sided 1–2)"'), { "typed level": 2 });
  assert.deepEqual(offences("<span>90% two-sided</span>"), { "typed level": 1 });
  // Not offences: the level from levels.js, a 90% that isn't a bound's level, comments.
  assert.deepEqual(offences('`≥ ${lo} · ${LEVEL_TEXT} one-sided`'), {});
  assert.deepEqual(offences('"90% of the fleet"'), {});
  assert.deepEqual(offences("// 90% one-sided, n.toLocaleString()\n  * toPrecision(3)"), {});
  assert.deepEqual(offences("formatNumber(n, { sig: 4 })"), {});
});

test("no file formats numbers on its own more than the baseline allows (it may only shrink)", () => {
  const baseline = JSON.parse(readFileSync(BASELINE_PATH, "utf8"));
  const now = counts();
  if (process.env.UPDATE_FORMAT_BASELINE) {
    const raised = [];
    for (const [file, found] of Object.entries(now)) {
      for (const [rule, n] of Object.entries(found)) {
        if (n > countOf(baseline.files, file, rule)) raised.push(`src/${file} ${rule}: ${n}`);
      }
    }
    assert.deepEqual(raised, [], "The baseline may only shrink: format these with format.js instead.");
    writeFileSync(BASELINE_PATH, `${JSON.stringify({ ...baseline, files: now }, null, 2)}\n`);
    return;
  }
  const over = [];
  const under = [];
  const files = new Set([...Object.keys(now), ...Object.keys(baseline.files)]);
  for (const file of [...files].sort()) {
    for (const rule of Object.keys(RULES)) {
      const n = countOf(now, file, rule);
      const allowed = countOf(baseline.files, file, rule);
      if (n > allowed) over.push(`src/${file} ${rule}: ${n} (allowed ${allowed})`);
      else if (n < allowed) under.push(`src/${file} ${rule}: ${n} (baseline ${allowed})`);
    }
  }
  assert.deepEqual(over, [], "Format numbers with format.js (formatNumber, formatCount, formatWithUnit, formatBound, …) and take a bound's level from levels.js; see docs/design-system/components/format.md.");
  assert.deepEqual(under, [], "Fewer than the baseline: lower these counts in src/formatGuard.baseline.json (or run UPDATE_FORMAT_BASELINE=1 node --test src/formatGuard.test.js).");
});
