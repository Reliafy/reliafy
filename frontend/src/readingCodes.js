// The status column for a repairable or accelerated life fit, from a dataset's
// reading (datasetReading.js). A reading's c can be words ("Failed", "Running":
// c_map) or 1 = failed (c_invert). A 0/1 column the reading left out that says
// the same thing row for row (the same counts of each code) is used in its
// place, and the flow says so; with none, the column goes as it is with what
// its values mean. Pure, so `node --test src/` covers it.
import { notUsedReason } from "./datasetReading.js";
import { censorInverted } from "./datasetGuess.js";
import { roleName } from "./roleNames.js";

const key = (v) => String(v ?? "").trim().toLowerCase();

// The counts of each code the reading's c gives ({ "0": 34, "1": 26 }), from
// the column's value counts, or null when they aren't known.
function codeCounts(r, fact) {
  const values = fact?.values;
  if (!values) return null;
  const out = {};
  if (r.c_map && Object.keys(r.c_map).length) {
    const codes = Object.fromEntries(Object.entries(r.c_map).map(([v, code]) => [key(v), String(code)]));
    for (const [v, n] of Object.entries(values)) {
      const code = codes[key(v)];
      if (code === undefined) return null;
      out[code] = (out[code] || 0) + n;
    }
    return out;
  }
  const flip = { 0: "1", 1: "0" };
  for (const [v, n] of Object.entries(values)) {
    const code = flip[key(v)] ?? key(v);
    out[code] = (out[code] || 0) + n;
  }
  return out;
}

const sameCounts = (a, b) => {
  const ka = Object.keys(a).filter((k) => a[k]);
  const kb = Object.keys(b || {}).filter((k) => b[k]);
  return ka.length === kb.length && ka.every((k) => String(a[k]) === String(b[String(k)]));
};

// { c, from, words, flipped }: ``c`` the column to send; ``from`` the reading's
// own c when another column stands in for it; ``words`` (c_map) or ``flipped``
// (c_invert) what the column's values mean where they aren't codes.
export function codedStatus(r, facts = {}, nRows = 0) {
  const c = r?.c || "";
  const words = r?.c_map && Object.keys(r.c_map).length ? r.c_map : null;
  if (!c || (!words && !r.c_invert)) return { c, from: null, words: null, flipped: false };
  const want = codeCounts(r, facts[c]);
  const alt = want && [...(r.not_used || []), ...(r.z || [])].find((col) => col !== c
    && notUsedReason(col, facts[col], nRows) === "a status" && !censorInverted(col)
    && sameCounts(want, facts[col]?.values));
  if (alt) return { c: alt, from: c, words: null, flipped: false };
  return { c, from: null, words, flipped: !words };
}

// The note when another column stands in for the reading's c.
export function codedStatusNote(s) {
  return s?.from
    ? `This model reads the status as 0/1 codes, so it uses “${s.c}” for ${roleName("c")}, which says the same as “${s.from}” row for row.`
    : null;
}

// A per-row unit column (u) can't be read by these fits: every row's time must be in one unit.
export function unitColumnProblem(r) {
  return r?.u
    ? `This model needs every time in one unit, and the reading converts “${r.u}” row by row. Change the reading to a column in one unit.`
    : null;
}
