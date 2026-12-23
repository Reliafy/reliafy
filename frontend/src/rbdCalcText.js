// Plain words for the RBD calculator's figures: a reliability that keeps the
// digits that matter near 1, a failure probability with its "1 in N", and the
// time it's over. Display only: every number comes from the calculation.
import { formatBound, formatChanceSig, formatCount, formatDecimals, formatNumber, formatPercent, formatPlain, formatTarget, formatWithUnit, roundSig } from "./format.js";
import { unitInText } from "./components/unitText.js";
import { windowWords } from "./lifeResults.js";
import { LEVEL_TEXT } from "./levels.js";
import { reliabilityPercent } from "./rbdMission.js";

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
    ? "Failure probability below 10⁻¹², the precision calculated."
    : `Failure probability ${formatProbability(f)}${n ? ` (1 in ${n})` : ""}.`;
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

// Is the importance table at a different time from the one in "Running
// time"? Compared at the four figures both are shown to, so a time typed as
// shown never counts as different.
export function importanceOutOfDate(impTime, evalT) {
  const a = Number(impTime);
  const b = Number(evalT);
  if (impTime == null || evalT == null || evalT === "" || !Number.isFinite(a) || !Number.isFinite(b) || b <= 0) return false;
  return roundSig(a, 4) !== roundSig(b, 4);
}

// The importance table's rows: the most to gain first, by improvement potential (Birnbaum where a
// diagram has none); equal ones keep the diagram's order.
export function importanceOrder(importance) {
  const ids = Object.keys(importance?.birnbaum || {});
  const by = importance?.improvement_potential || importance?.birnbaum || {};
  const v = (id) => (Number.isFinite(by[id]) ? by[id] : -Infinity);
  return ids.map((id, i) => [id, i]).sort((a, b) => (v(b[0]) - v(a[0]) || 0) || a[1] - b[1]).map(([id]) => id);
}

// The line for the folded importance table: the block with the most to gain, and how much. "" when no
// block has any.
export function mostToGain(importance, labels = {}) {
  const gain = importance?.improvement_potential || {};
  const [top] = importanceOrder(importance);
  if (!top || !(gain[top] > 0)) return "";
  const ties = Object.values(gain).filter((v) => Math.abs(v - gain[top]) <= 1e-9 * gain[top]).length;
  const by = `+${formatNumber(gain[top], { sig: 3 })}`;
  return ties > 1 ? `Most to gain: ${ties} blocks alike, ${by} each` : `Most to gain: ${labels[top] || top}, ${by}`;
}

// The line for the folded path and cut sets: how many of each, and the single points of failure (the
// server's own list), at most ``most`` of them named.
export function setsInShort(structure, most = 3) {
  const many = (n, word) => `${formatCount(n)} ${word}${n === 1 ? "" : "s"}`;
  const alone = Array.isArray(structure?.single_points) ? structure.single_points : [];
  const named = alone.slice(0, most).join(", ") + (alone.length > most ? ` and ${formatCount(alone.length - most)} more` : "");
  return [
    many(structure?.n_min_path_sets ?? structure?.min_path_sets?.length ?? 0, "path set"),
    structure?.cut_sets_complete === false ? `cut sets of up to ${structure.cut_sets_max_order} blocks` : many(structure?.min_cut_sets?.length ?? 0, "cut set"),
  ].join(", ") + (alone.length ? ` · ${alone.length === 1 ? "Single point" : "Single points"} of failure: ${named}` : "");
}

// The importance table's heading: the time it's at, and why that time —
// the "Running time" asked for, or (none typed) where the system
// reliability falls to 90%. ``shared``: on a page with no Evaluate box (a shared link), so it isn't
// told to type in one.
export function importanceHeading(importance, unit, shared = false, anyTime = false) {
  if (anyTime || !importance || importance.time == null) return null;
  const at = timeInWords(roundSig(Number(importance.time), 4), unit);
  if (shared) {
    return { at, why: importance.time_basis === "reliability_90" ? "where the system reliability falls to 90%" : null };
  }
  if (importance.time_basis === "given") return { at, why: "the time you asked about (Running time)" };
  if (importance.time_basis === "reliability_90") {
    return { at, why: "where the system reliability falls to 90%: type a Running time to rank at another time" };
  }
  return { at, why: "type a Running time to rank at another time" };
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
// ``shot`` is the result's one_shot_bound: with no band bound, the one-shot blocks' own test counts
// still bound the chance of surviving, and the statement says so rather than "No bounds" (ANA-OSD-02).
export function boundsStatement({ band, asked, reason = null, shot = null }) {
  const out = bandBoundsStatement({ band, asked, reason });
  if (out.bounds || !shot?.sf_lower) return out;
  const lv = `${Math.round(Number(shot.level ?? 0.9) * 100)}%`;
  return {
    bounds: false,
    oneShot: true,
    text: `One-shot bound only: the one-shot blocks' test counts give a ${lv} one-sided lower bound on the chance of surviving (in Details, every other block at its point value). ${out.text.replace(/^No bounds: /, "Otherwise no bounds: ")}`,
  };
}

function bandBoundsStatement({ band, asked, reason = null }) {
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
    return { bounds: false, text: "No bounds: they come from blocks with a model fitted to data, and every block here was typed in." };
  }
  if (asked) {
    return { bounds: false, text: "No bounds: the confidence band isn't worked out for this diagram (see the notes)." };
  }
  if (reason === "shared-hand") {
    return { bounds: false, text: "No bounds: they come from blocks with a model fitted to data, and every block here was typed in." };
  }
  if (reason === "shared") {
    return { bounds: false, text: "No bounds: this result was worked out without the confidence band, so it shows point values only." };
  }
  if (reason === "hand") {
    return { bounds: false, text: `No bounds: they come from blocks with a model fitted to data, and every block here was typed in. With fitted models, lives and reliability get a ${LEVEL_TEXT} one-sided lower bound.` };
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

// A reliability (a chance of surviving) as a percentage, four significant figures of its smaller
// side so a figure near 100% never rounds up to it: 0.2205 → "22.05%", 0.99994 → "99.994%".
export function reliabilityPct(v) {
  if (v == null || v === "" || !Number.isFinite(Number(v))) return MISSING;
  const r = Number(v);
  if (1 - r < TINY) return "100%";
  return formatChanceSig(r, { sig: 4 });
}

const KEY_FIGURES = 4;
const NO_REPAIRS = "with no repairs";
// A non-repairable diagram's answer assumes this, and it moves the number most: a line of its own under the figures.
export const NO_REPAIRS_NOTE = "Nothing is repaired: a block that fails stays failed.";
export const REPAIRS_WHERE = "For a system that's mended, set A block that fails to Is repaired on the Builder tab.";

// A non-repairable diagram's key figures (docs/design-system/components/StatTile.md): labelled
// numbers only, at most four tiles; the figures past the fourth, and the secondary ones, go to
// Details rows. Order: the answer at the time asked about, common cause with and without, the mean
// life, B10, a design life at a target other than 90%, B50. Reliabilities are percentages; times
// carry their unit with the value. Every number comes from the calculation.
//
//   kind        result.kind ("first_failure": a repairable diagram's time to its first stoppage)
//   now / survived   "as of now", or the age survived (conditional), for the wording
//   t, r, bound      the time asked about, the system reliability there and its one-sided bound
//                    ({ value, level }, reliabilityBoundOf)
//   ccf         result.ccf ({ time, reliability_with, reliability_without, groups, mttf_without? }); with
//               one, every life is labelled "with common cause" and the one without goes to Details
//   timeChosen  false: ``t`` is a default nobody chose (a shared page): a Details row, not a key figure
//   mttf, blife, band, designLife, counts, shot ({ low, blocks, level }) as on the result
//   before      the answer the diagram had before its last change ({ label, value, hint? }), beside the answer
// Returns { tiles: [{ key, label, value, hint? }], rows: [{ label, value }], figures: every key figure in
// order, the ones past the tiles too }.
export function rbdKeyFigures({ kind = null, unit = "", now = false, survived = 0, t = null, r = null, bound = null,
                                ccf = null, mttf = null, blife = null, band = null, designLife = null,
                                counts = null, shot = null, anyTime = false, timeChosen = true, before = null } = {}) {
  const u = unitInText(unit || "");
  const time = (v) => `${formatNumber(v, { sig: 4 })}${u ? ` ${u}` : ""}`;
  const level = band?.level;
  const lifeHint = (iv) => (iv && level ? lifeBoundText(iv, level, unit) : null);
  const relBound = (b) => (b ? formatBound(null, { lower: b.value }, { side: "lower", level: b.level, fmt: reliabilityPct }) || null : null);
  const from = now ? " from now" : "";
  const chance = kind === "first_failure" ? "Chance of no stoppage" : "Reliability";
  const cands = [];
  const rows = [];

  const a = answerAtTime({ r, t, unit, now, survived });
  const hasCcf = !!(ccf && ccf.groups?.length > 0 && ccf.reliability_with != null && ccf.reliability_without != null);
  const ccfOver = hasCcf ? answerAtTime({ r: ccf.reliability_with, t: roundSig(Number(ccf.time), 4), unit, now, survived })?.over : null;
  // The common-cause figures are at the time the importances are for: the time asked about when
  // one was typed, so the answer is already the "with" figure.
  const ccfAtT = hasCcf && a && !importanceOutOfDate(ccf.time, t);
  // One-shot blocks alone: one chance, whatever the running time, and no life to read.
  if (anyTime) {
    const both = relBound(bound) || (shot?.low != null ? relBound({ value: shot.low, level: shot.level }) : null);
    const tiles = [{ key: "answer", label: "Reliability", value: reliabilityPct(r), hint: both }];
    if (hasCcf) tiles[0].label += ", with common cause";
    if (before) tiles.push({ key: "before", ...before });
    if (hasCcf) tiles.push({ key: "ccf-without", label: "Reliability, without common cause", value: reliabilityPct(ccf.reliability_without) });
    return { tiles, rows: [{ label: "Failure probability", value: formatChanceSig(1 - r) }] };
  }
  if (a) {
    // No repairs, said with the number: a pump that's put back within the day is available far more of the
    // time than this. (A first stoppage has its repairs in it.)
    cands.push({ key: "answer", label: `${chance} over ${a.over}${ccfAtT ? ", with common cause" : ""}`, value: reliabilityPct(r),
      hint: relBound(bound), basis: kind === "first_failure" ? null : NO_REPAIRS });
    if (before) cands.push({ key: "before", ...before });
  }
  if (hasCcf) {
    if (!ccfAtT) cands.push({ key: "ccf-with", label: `${chance} over ${ccfOver}, with common cause`, value: reliabilityPct(ccf.reliability_with) });
    cands.push({ key: "ccf-without", label: `${chance} over ${ccfAtT ? a.over : ccfOver}, without common cause`, value: reliabilityPct(ccf.reliability_without) });
  }
  // Beside the with/without reliabilities, the lives say which they are: all with common cause.
  const withCc = hasCcf ? ", with common cause" : "";
  const mttfLabel = kind === "first_failure" ? `Mean time to first failure${from}`
    : now ? "Mean remaining life" : survived > 0 ? "Mean residual life" : "Mean life (MTTF)";
  if (mttf != null && Number.isFinite(Number(mttf))) {
    cands.push({ key: "mttf", label: `${mttfLabel}${withCc}`, value: time(mttf), hint: lifeHint(band?.mttf) });
  }
  if (blife?.b10 != null) cands.push({ key: "b10", label: `B10 life${from}${withCc}`, value: time(blife.b10), hint: lifeHint(band?.blife?.b10) });
  // At 90% the design life is the B10 life: shown once.
  const dl = designLife;
  if (dl && !(dl.time != null && blife?.b10 != null && Math.abs(dl.target - 0.9) < 1e-9)) {
    const label = `Design life at ${formatTarget(dl.target)} reliability${dl.from === "now" ? ", from now" : dl.from === "age" ? ", past the age survived" : ""}${withCc}`;
    if (dl.time != null) cands.push({ key: "design", label, value: time(dl.time), hint: lifeHint(band?.design_life) });
    else if (dl.message) rows.push({ label, value: dl.message });
  }
  if (blife?.b50 != null) cands.push({ key: "b50", label: `B50 life${from}${withCc}`, value: time(blife.b50), hint: lifeHint(band?.blife?.b50) });

  // Nobody chose the time (a shared page of a diagram not calculated at one): the lives, which need
  // none, are the key figures, and the reliability is a Details row that says how its time came about.
  // A customer's page had "Reliability over the first 28,430 hours 6.876%" among its answers.
  if (!timeChosen && cands[0]?.key === "answer" && cands.length > 1) {
    const answer = cands.shift();
    rows.push({ label: answer.label, value: `${answer.value} (${["no time was chosen: this is the middle of the chart", answer.hint, answer.basis].filter(Boolean).join(" · ")})` });
  }
  // What an answer rests on is said with its tile; a table of several designs has it once, in their sections.
  const tiles = cands.slice(0, KEY_FIGURES).map(({ basis, ...c }) => (basis ? { ...c, hint: [c.hint, basis].filter(Boolean).join(" · ") } : c));
  const more = cands.slice(KEY_FIGURES).map((c) => ({ label: c.label, value: c.hint ? `${c.value} (${c.hint})` : c.value }));
  if (a) {
    const f = 1 - Number(r);
    const n = oneIn(f);
    const fb = bound && 1 - bound.value >= 1e-6
      ? formatBound(null, { upper: 1 - bound.value }, { side: "upper", level: bound.level, fmt: formatProbability }) : "";
    rows.unshift({
      label: `Failure probability over ${a.over}`,
      value: f < TINY ? "Below 10⁻¹², the precision calculated" : `${formatProbability(f)}${n ? ` (1 in ${n})` : ""}${fb ? ` · ${fb}` : ""}`,
    });
  }
  if (a && shot?.low != null) {
    rows.push({
      label: `${chance} bound with the tests behind ${shot.blocks.join(", ")} (the other blocks at their point values)`,
      value: formatBound(null, { lower: shot.low }, { side: "lower", level: shot.level || 0.9, fmt: reliabilityPct }) || MISSING,
    });
  }
  rows.push(...more);
  if (hasCcf && mttf != null && ccf.mttf_without != null && Number.isFinite(Number(ccf.mttf_without))) {
    rows.push({ label: `${mttfLabel}, without common cause`, value: time(ccf.mttf_without) });
  }
  if (hasCcf) {
    rows.push({
      label: "Common-cause groups",
      value: ccf.groups.map((g) => (g.shocks
        ? `${g.members.join(" & ")}: shocks once every ${time(1 / g.shocks.rate)}`
        : `${g.members.join(" & ")}: ${g.alpha?.length ? `α ${g.alpha.map((x) => formatNumber(x, { sig: 3 })).join(", ")}, so β ` : "β "}${formatPercent(g.beta)}`)).join("; "),
    });
  }
  if (counts) rows.push({ label: "Blocks", value: `${formatCount(counts.blocks)}${counts.text ? ` (${counts.text})` : ""}` });
  return { tiles, rows, figures: cands.map(({ basis: _basis, ...c }) => c) };
}

// The time a shared diagram's R(t) is read at (PublicRbd): the time its owner calculated it at
// (``evaluated_at`` from the server), else the middle of the computed axis, as the builder
// prefills. Either way the figure is labelled with its time; one nobody chose is under Details.
export const timeWasChosen = (evaluatedAt) => Number.isFinite(evaluatedAt) && evaluatedAt > 0;
// A report's section (as its readers get it) whose key figures are its lives alone, because no time was
// chosen for its reliability here or on the diagram.
export function noTimeChosen({ collection, artifact: a }) {
  return collection === "rbds" && !!a?.analysis?.system?.sf && a.analysis.kind !== "repairable" && !a.analysis.any_time
    && !timeWasChosen(a.evaluated_at);
}
export function publicEvalTime(evaluatedAt, time) {
  if (timeWasChosen(evaluatedAt)) return evaluatedAt;
  if (!time?.length) return null;
  return roundSig(time[time.length - 1] / 2, 4);
}

// A shared non-repairable diagram's key figures (rbdKeyFigures' ``{ tiles, rows }``, with the time ``t``
// chosen for them, or null), each with its bound where the result has one; null for any other diagram, and where
// nothing could be calculated.
export function publicRbdFigures(a) {
  const r = a?.analysis;
  if (!r || r.kind === "repairable" || r.kind === "network" || !r.system?.sf) return null;
  const t = publicEvalTime(a.evaluated_at, r.time);
  const i = (r.time || []).findIndex((x) => Math.abs(x - t) <= 1e-9 * Math.max(1, Math.abs(t)));
  const at = (ys) => (r.any_time ? ys[0] : i < 0 ? null : ys[i]);
  const band = r.band || null;
  const bounded = Array.isArray(band?.sf_lower) && Array.isArray(band?.sf_upper);
  return { t: i < 0 || !timeWasChosen(a.evaluated_at) ? null : t, r: at(r.system.sf), ...rbdKeyFigures({
    kind: r.kind, unit: r.unit, now: !!r.current_state, survived: r.conditional_age || 0,
    t: i < 0 ? null : t, r: at(r.system.sf), bound: bounded ? reliabilityBoundOf(band, at) : null, ccf: r.ccf, mttf: r.mttf, blife: r.blife, band,
    anyTime: !!r.any_time, timeChosen: timeWasChosen(a.evaluated_at),
  }) };
}

// A shared diagram's answer line under its name (views/PublicArtifact.jsx), as a shared model's: the
// reliability at the time it's read at, then its mean life and B10 life (the lives alone when nobody
// chose a time). Empty for a repairable diagram (its availability leads its own card) and where nothing
// could be calculated.
export function publicRbdAnswer(a) {
  const r = a?.analysis;
  if (r?.kind === "network") {
    const time = (v) => formatWithUnit(v, unitInText(r.unit || ""));
    return [`Reliability at ${time(r.t)} ${reliabilityPercent(r.reliability)}`,
      ...(r.mttf == null ? [] : [`Mean time until its points part ${time(r.mttf)}`])];
  }
  return (publicRbdFigures(a)?.tiles || []).slice(0, 3).map((f) => `${f.label} ${f.value}`);
}

// A non-repairable diagram's result card: how its figures were found, and whether that's free, said
// on the card as other results say it (EDU-J05). Exact R(t) from each block's exact reliability, with
// the MTTF and B-lives read numerically off that curve; a standby block with no exact answer is
// simulated (Pro), and named. ``{ method, text }``, or null where the result says it its own way
// (a repairable diagram's first failure). That nothing is repaired is its own line (NO_REPAIRS_NOTE).
export function reliabilityMethod(result) {
  if (!result || result.first_failure) return null;
  if (result.any_time) {
    return { method: "exact", text: "From each block's chance of working. Every block is one-shot, so the running time doesn't change it. No simulation. Free." };
  }
  const runs = result.simulated?.blocks || [];
  if (runs.length) {
    const names = runs.map((b) => `“${b.label}”`).join(", ");
    const lives = Math.max(...runs.map((b) => Number(b.lives) || 0));
    return {
      method: "simulated",
      text: `${names} simulated from ${formatCount(lives)} lifetimes${runs.length > 1 ? " each" : ""} (Pro); `
        + "the rest of the diagram exact.",
    };
  }
  return { method: "exact", text: "R(t) from each block's exact reliability; MTTF and B-lives worked out from that "
    + "curve. No simulation. Free." };
}

// "106 h", "17.3 min": a downtime per year (or a gain in it) to three
// significant figures, small values in minutes (ANA-RBD-33: "≈ 110 h" hid
// 106.4 h; the house rule is 3–4 significant figures).
export function downtimeText(h) {
  if (h == null || !Number.isFinite(h)) return null;
  if (h > 0 && h * 60 < 1) return `${formatNumber(h * 3600, { sig: 3 })} s`;
  if (h > 0 && h < 1) return `${formatNumber(h * 60, { sig: 3 })} min`;
  return `${formatNumber(h, { sig: 3 })} h`;
}

// "0.001501 /hour (13.15 a year)": the long-run failure (stop) frequency to
// four significant figures, with the stops a year beside it when the time
// unit converts to hours (``hoursPerUnit``: hours in one unit).
export function failureFrequencyText(freq, unit = "", hoursPerUnit = null) {
  if (freq == null || !Number.isFinite(Number(freq))) return MISSING;
  const per = unit ? ` /${unitInText(unit).replace(/s$/, "")}` : "";
  const text = `${formatNumber(freq, { sig: 4 })}${per}`;
  if (!hoursPerUnit) return text;
  return `${text} (${formatNumber((Number(freq) * 8760) / hoursPerUnit, { sig: 4 })} a year)`;
}
