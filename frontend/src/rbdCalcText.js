// Plain words for the RBD calculator's figures: a reliability that keeps the
// digits that matter near 1, a failure probability with its "1 in N", and the
// time it's over. Display only: every number comes from the calculation.
import { formatBound, formatCount, formatDecimals, formatNumber, formatPercent, formatPlain, roundSig } from "./format.js";
import { unitInText } from "./components/unitText.js";
import { windowWords } from "./lifeResults.js";
import { LEVEL_TEXT } from "./levels.js";

const MISSING = "—";
// Below this a failure probability is rounding, not a result.
const TINY = 1e-12;

// A reliability to four significant figures, except near 1, where it keeps
// enough decimals for the gap to 1 to show to two figures: 0.99994, not 0.9999
// (which would hide a failure probability of 6 in 100,000).
export function formatReliability(v) {
  if (v == null || !Number.isFinite(Number(v))) return MISSING;
  const r = Number(v);
  if (1 - r < TINY) return "1";
  if (r <= 0) return "0";
  if (r > 0.999) return formatDecimals(r, { max: Math.min(12, Math.floor(-Math.log10(1 - r)) + 2) });
  if (r < 1e-3) return formatNumber(r, { sig: 3 });
  return formatNumber(r, { sig: 4 });
}

const SUPERSCRIPT = { "-": "⁻", 0: "⁰", 1: "¹", 2: "²", 3: "³", 4: "⁴", 5: "⁵", 6: "⁶", 7: "⁷", 8: "⁸", 9: "⁹" };

// A small probability as "6.0 × 10⁻⁵"; from 1% up, a percentage ("10%").
export function formatProbability(p) {
  if (p == null || !Number.isFinite(Number(p))) return MISSING;
  const f = Number(p);
  if (f <= 0) return "0";
  if (f >= 0.01) return formatPercent(f);
  const [m, e] = f.toExponential(1).split("e");
  return `${m} × 10${String(Number(e)).split("").map((c) => SUPERSCRIPT[c]).join("")}`;
}

// "16,700" in "about 1 in 16,700": for a failure probability under 1% (above
// that, the percentage says it plainly).
export function oneIn(p) {
  const f = Number(p);
  if (!(f > 0 && f < 0.01)) return null;
  return formatPlain(1 / f);
}

// "1 hour", "8,760 hours", "200 cycles": a time the user typed, in words.
export function timeInWords(t, unit) {
  const n = Number(t);
  const num = formatPlain(n, { sig: 6 });
  const u = unitInText(unit || "");
  if (!u) return num;
  return `${num} ${n === 1 && /s$/.test(u) && u !== u.toUpperCase() ? u.slice(0, -1) : u}`;
}

// The answer at the time the user asked about: what the reliability is over,
// the reliability, and the failure probability in words.
export function answerAtTime({ r, t, unit, now = false, survived = 0 }) {
  if (r == null || !Number.isFinite(Number(r)) || t == null || t === "") return null;
  const span = timeInWords(t, unit);
  const over = now
    ? `the next ${span}`
    : survived > 0
    ? `a further ${span}, having survived ${timeInWords(survived, unit)} (ages ${windowWords(survived, t, unit)})`
    : `the first ${span}`;
  const f = 1 - Number(r);
  const n = oneIn(f);
  const failure = f < TINY
    ? "No failures expected in that time, to the precision calculated."
    : `Failure probability ${formatProbability(f)}${n ? `: about 1 in ${n} systems fail in that time` : ""}.`;
  return { over, reliability: formatReliability(r), failure };
}

// A life's (MTTF, B-life, design life) lower bound from the fitted blocks'
// draws, as the app's rule has it: one-sided, at the band's level. A result
// from before the rule has only the two-sided interval: its lower end, which
// is a lower bound at (1 + level) / 2, is given at that level. ``{ value,
// level }``, or null when there is no bound.
export function lifeBoundOf(interval, level) {
  if (!interval) return null;
  const lv = Number(level);
  if (!(lv > 0 && lv < 1)) return null;
  if (interval.bound != null && Number.isFinite(Number(interval.bound))) return { value: Number(interval.bound), level: lv };
  if (interval.lower != null && Number.isFinite(Number(interval.lower))) return { value: Number(interval.lower), level: (1 + lv) / 2 };
  return null;
}

const four = (n) => formatNumber(n, { sig: 4 });
const pct4 = (n) => `${formatNumber(n * 100, { sig: 4 })}%`;

// The design system's row form, where the bound has its own line or cell:
// "≥ 1,880 hours · 90% one-sided". Null when there is no bound.
export function lifeBoundText(interval, level, unit = "") {
  const b = lifeBoundOf(interval, level);
  return b ? formatBound(null, { lower: b.value }, { side: "lower", level: b.level, unit: unitInText(unit || ""), fmt: four }) || null : null;
}

// Its bracket beside the life in running text: "(at least 1,880 hours, 90% one-sided)".
export function lifeBoundSentence(interval, level, unit = "") {
  const b = lifeBoundOf(interval, level);
  return b ? formatBound(null, { lower: b.value }, { side: "lower", level: b.level, unit: unitInText(unit || ""), form: "bracket", fmt: four }) || null : null;
}

// A reliability's two-sided interval in the row form: "87.63%–95.21% · 90% two-sided".
export function reliabilityIntervalText(lower, upper, level) {
  if (lower == null || upper == null || !Number.isFinite(Number(lower)) || !Number.isFinite(Number(upper))) return null;
  return formatBound(null, { lower: Number(lower), upper: Number(upper) }, { level: Number(level) || 0.9, fmt: pct4 }) || null;
}

// A reliability's one-sided lower bound in the row form: "≥ 89.22% · 90% one-sided".
export function reliabilityBoundText(bound, level) {
  if (bound == null || !Number.isFinite(Number(bound))) return null;
  return formatBound(null, { lower: Number(bound) }, { side: "lower", level: Number(level) || 0.9, fmt: pct4 }) || null;
}

// A chance of surviving (the reliability at a time, the chance of no stoppage) and its lower
// bound from the fitted blocks' draws, as the app's rule has it: the complement of a chance of
// failing, so one-sided lower at the band's level (``band.sf_bound``), while the band drawn
// stays two-sided. ``read(ys)`` reads one of the band's arrays at the time asked about. A result
// from before the rule has only the two-sided band: its lower end, a lower bound at
// (1 + level) / 2, is given at that level. ``{ value, level }``, or null with no bound.
export function reliabilityBoundOf(band, read) {
  if (!band) return null;
  const lv = Number(band.level);
  if (!(lv > 0 && lv < 1)) return null;
  const at = (ys) => {
    const v = Array.isArray(ys) ? read(ys) : null;
    return v != null && Number.isFinite(Number(v)) ? Math.min(1, Math.max(0, Number(v))) : null;
  };
  const one = at(band.sf_bound);
  if (one != null) return { value: one, level: lv };
  const two = at(band.sf_lower);
  return two != null ? { value: two, level: (1 + lv) / 2 } : null;
}

// Its bracket beside the figure: "(at least 0.9123, 90% one-sided)".
export function reliabilitySentence(b) {
  return b ? formatBound(null, { lower: b.value }, { side: "lower", level: b.level, form: "bracket", fmt: formatReliability }) || null : null;
}

// The chance of failing it bounds, on the other side: "(at most 8.8%, 90% one-sided)".
export function failureSentence(b) {
  return b ? formatBound(null, { upper: 1 - b.value }, { side: "upper", level: b.level, form: "bracket", fmt: formatProbability }) || null : null;
}

// The row form under a figure: R(t) "≥ 0.9123 · 90% one-sided", F(t) "≤ 0.0877 · 90% one-sided".
export function reliabilityRow(b, fn = "sf") {
  if (!b) return null;
  return fn === "sf"
    ? formatBound(null, { lower: b.value }, { side: "lower", level: b.level, fmt: formatReliability })
    : formatBound(null, { upper: 1 - b.value }, { side: "upper", level: b.level });
}

// Is the importance table at a different time from the one in "Evaluate at
// t"? Compared at the four figures both are shown to, so a time typed as
// shown never counts as different.
export function importanceOutOfDate(impTime, evalT) {
  const a = Number(impTime);
  const b = Number(evalT);
  if (impTime == null || evalT == null || evalT === "" || !Number.isFinite(a) || !Number.isFinite(b) || b <= 0) return false;
  return roundSig(a, 4) !== roundSig(b, 4);
}

// The importance table's heading: the time it's at, and why that time —
// the "Evaluate at t" asked for, or (none typed) where the system
// reliability falls to 90%.
export function importanceHeading(importance, unit) {
  if (!importance || importance.time == null) return null;
  const at = timeInWords(roundSig(Number(importance.time), 4), unit);
  if (importance.time_basis === "given") return { at, why: "the time you asked about (Evaluate at t)" };
  if (importance.time_basis === "reliability_90") {
    return { at, why: "where the system reliability falls to 90%: type an Evaluate at t to rank at another time" };
  }
  return { at, why: "type an Evaluate at t to rank at another time" };
}

// The confidence band's default: on where every block with a life model uses a saved one
// (a fit, a Bayesian update or a library rate: something with an uncertainty to carry through),
// and the diagram is small enough to work it out in a second or two; otherwise off, and the
// result says why there are no bounds. Blocks that never fail, junctions, Input and Output don't
// count; nor does a sub-system (its own blocks decide). ``{ on, reason }``: reason is "hand"
// (every model was entered by hand), "mixed" (some were), "big" (too many blocks for the default), "none" (no
// block has a model yet) or null.
export const BAND_AUTO_MAX_BLOCKS = 20;
const MODEL_TYPES = new Set(["component", "series", "parallel", "standby", "loadshare"]);
export function bandDefault(nodes) {
  const blocks = (nodes || []).filter((n) => MODEL_TYPES.has(n?.type) && !n.data?.repeat_of && n.data?.state !== "working");
  if (!blocks.length || !blocks.some((n) => n.data?.model)) return { on: false, reason: "none" };
  const saved = blocks.filter((n) => n.data?.model?.source === "saved").length;
  if (!saved) return { on: false, reason: "hand" };
  if (saved < blocks.length) return { on: false, reason: "mixed" };
  if (blocks.length > BAND_AUTO_MAX_BLOCKS) return { on: false, reason: "big" };
  return { on: true, reason: null };
}

// The one statement every non-repairable result carries about its bounds (the app's rule:
// lives get a one-sided lower bound, everything else a two-sided interval, both at 90% unless
// another level is picked). ``band`` is the result's band (null when none was worked out);
// ``asked`` whether the band was on; ``reason`` bandDefault's reason when it was off.
export function boundsStatement({ band, asked, reason = null }) {
  const pct = (lv) => `${Math.round(Number(lv) * 100)}%`;
  if (band && (band.uncertain || []).length > 0) {
    const lv = pct(band.level ?? 0.9);
    return {
      bounds: true,
      text: `Bounds: lives (MTTF, B-lives, design life) and the chance of surviving get a ${lv} one-sided lower bound; the shaded band is ${lv} two-sided.`,
    };
  }
  if (asked && band) {
    // Say why from the blocks the band kept fixed: a fitted regression (AFT, PH)
    // block isn't hand-entered, it's kept at its fitted curve.
    const why = (band.fixed || []).map((f) => String(f.reason || ""));
    const has = (word) => why.some((r) => r.startsWith(word));
    if (why.length && !why.every((r) => r.startsWith("hand-entered"))) {
      const parts = [];
      if (has("regression")) parts.push("regression (covariate) blocks are kept at their fitted curve, so no band yet");
      if (has("condition-based")) parts.push("condition-based blocks are kept at their unit's prediction");
      if (has("non-parametric")) parts.push("non-parametric blocks have no parameters to draw");
      if (has("load-sharing")) parts.push("load-sharing groups are kept at their fitted load-life model");
      if (has("hand-entered")) parts.push("the others' models were entered by hand");
      if (!parts.length) parts.push(`no block has a fit's uncertainty to draw from (${why[0]})`);
      return { bounds: false, text: `No bounds: ${parts.join("; ")}.` };
    }
    return { bounds: false, text: "No bounds: every block's model was entered by hand, so there is no fit uncertainty to carry through. Pick saved, fitted models for the blocks to get them." };
  }
  if (asked) {
    return { bounds: false, text: "No bounds: the confidence band isn't worked out for this diagram (see the notes)." };
  }
  if (reason === "shared") {
    return { bounds: false, text: "No bounds: this result was worked out without the confidence band, so it shows point values only." };
  }
  if (reason === "hand") {
    return { bounds: false, text: `No bounds: the blocks' models were entered by hand, so there is no fit uncertainty to carry through. Pick saved, fitted models for a ${LEVEL_TEXT} one-sided lower bound on lives and on reliability.` };
  }
  const why = reason === "mixed" ? "some blocks' models were entered by hand, so the band is off"
    : reason === "big" ? `the band is off by default on a diagram this size (over ${BAND_AUTO_MAX_BLOCKS} blocks), as it takes a while`
    : "the confidence band is off";
  return {
    bounds: false,
    text: `No bounds: ${why}. Turn on Confidence band for a ${LEVEL_TEXT} one-sided lower bound on lives and on reliability.`,
  };
}

// The Calculator's "Blocks" card: how many blocks the result covers, and how many units
// they stand for when that differs (a Parallel ×4 block is one block of 4 units; a standby group
// is its duty unit and its spares; load-sharing its units). A sub-system's units are its own
// diagram's, so they're left out of the units and said so. ``resultNodes`` are the result's
// blocks ({id, type}), ``graphNodes`` the diagram's (for each block's n). ``{ blocks, text }``,
// text "" when every block is one unit.
export function blockCounts(resultNodes, graphNodes) {
  const byId = new Map((graphNodes || []).map((n) => [n.id, n]));
  let units = 0;
  let subs = 0;
  let more = false;
  for (const r of resultNodes || []) {
    const data = byId.get(r.id)?.data || {};
    const type = r.type || byId.get(r.id)?.type;
    let u = 1;
    if (type === "subsystem") { subs += 1; continue; }
    if (type === "series" || type === "parallel") u = Math.max(1, Math.floor(Number(data.n ?? 2)) || 1);
    else if (type === "standby") u = 1 + Math.max(0, Math.floor(Number(data.spares ?? 1)) || 0);
    else if (type === "loadshare") u = Math.max(1, Math.floor(Number(data.units ?? 2)) || 1);
    if (u > 1) more = true;
    units += u;
  }
  const blocks = (resultNodes || []).length;
  if (!more) return { blocks, text: "" };
  return { blocks, text: `${formatCount(units)} units${subs ? `, plus ${subs} sub-system${subs === 1 ? "" : "s"}` : ""}` };
}

// "4.73" down and "8,755" up over a year of 8,760 hours: the two add up to the
// window as shown. Down keeps three significant figures; up is the window less
// down, kept to at least four figures and never rounded coarser than a whole
// unit (three figures turned 8,755.27 into "8,760", the whole window).
export function upDownSplit(window, downtime) {
  const w = Number(window);
  const d = Number(downtime);
  if (!Number.isFinite(w) || !Number.isFinite(d)) return { down: MISSING, up: MISSING };
  const down = Math.min(Math.max(0, d), w);
  const up = w - down;
  const whole = up >= 1 ? Math.floor(Math.log10(up)) + 1 : 1;
  return { down: formatNumber(down, { sig: 3 }), up: formatNumber(up, { sig: Math.max(4, whole) }) };
}
