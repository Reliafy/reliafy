// A degradation model's page in the model frame (modelFrame.js): its tabs,
// the answer line under its name, the figures read off its reliability curve
// and the plain words of its checks. Pure functions, so `node --test` covers
// them; DegradationResultView.jsx lays them out.
//
// Every figure here is read off what the fit returns: the population
// reliability curve with its two-sided confidence band, the life model's
// mean, the path comparison (AICc) and each reading's residual about its
// item's fitted path. Nothing is resampled or refitted.
import { dateText, dayAt } from "./degradationDates.js";
import { formatBound, formatCount, formatNumber, formatPercent, formatRange, singularUnit } from "./format.js";
import { LEVEL_TEXT } from "./levels.js";
import { TAB_LABELS, resolveTab } from "./modelFrame.js";
import { bestFitSentence, compareRows, timeAtValue } from "./lifeResults.js";
import { meanLifeAnswer } from "./meanLife.js";
import { unitInText } from "./components/unitText.js";
import { readingLeftOut } from "./degradation.js";

const LABELS = { ...TAB_LABELS, paths: "Paths" };

// Tab ids from before the frame ("Path plot", "Reliability", "Induced life"),
// mapped to the tab that holds that content now.
const ALIASES = {
  "path plot": "paths", path: "paths",
  rel: "calc", reliability: "calc",
  induced: "diag", "induced life": "diag", fit: "diag", stats: "diag",
};

const curvesOf = (results) => results?.life_model?.curves || null;
const hasCurve = (c) => Array.isArray(c?.x) && c.x.length > 1 && Array.isArray(c?.sf);

// Whether the readings' residuals came with the fit (models fitted since
// they were added to the result carry them).
export const hasResiduals = (results) => {
  const units = results?.units || [];
  return units.length > 0 && units.every((u) => Array.isArray(u.residuals));
};

// The path shapes compared when the fit chose one (path "best"): more than one.
export const hasPathRanking = (results) => (results?.path_selection || []).length > 1;

// The tabs, in order: Paths · Calculator · Model characteristics ·
// Diagnostics · Data. A tab with nothing to show is left out. ``modelId``
// (a saved model the viewer can ask) adds the induced-life check.
export function degradationTabs(results, { modelId = null } = {}) {
  const r = results || {};
  const curve = hasCurve(curvesOf(r));
  const mean = Number.isFinite(Number(r.life_model?.mean)) && r.life_model?.mean != null;
  const diag = !!modelId || hasPathRanking(r) || hasResiduals(r);
  return ["paths", curve && "calc", (curve || mean) && "chars", diag && "diag", "data"]
    .filter(Boolean)
    .map((id) => ({ id, label: LABELS[id] }));
}

// The tab to open: the one asked for (by id, an old id or its name), else
// the first.
export function resolveDegradationTab(tabs, wanted) {
  const w = String(wanted || "").trim().toLowerCase();
  return resolveTab(tabs, ALIASES[w] || w);
}

// ---- Reading the curve ---------------------------------------------------------

// A value of the curve ``y`` at ``t``, interpolated; null off the grid.
function valueAt(x, y, t) {
  if (!x?.length || !y || !Number.isFinite(t)) return null;
  if (t < x[0] || t > x[x.length - 1]) return null;
  for (let i = 1; i < x.length; i++) {
    if (t <= x[i]) {
      const a = y[i - 1];
      const b = y[i];
      if (a == null || b == null) return null;
      const f = x[i] === x[i - 1] ? 0 : (t - x[i - 1]) / (x[i] - x[i - 1]);
      return a + f * (b - a);
    }
  }
  return null;
}

// The reliability at a time with its band: { value, lower, upper, beyond, bound }.
// ``beyond``: the time is past the curve's end (where 99% have failed).
// ``bound``: the figure to state with it, by the app's rule for a chance of surviving: its
// one-sided lower bound off the curves' one-sided curve (``life_lower``, at ``lifeBoundLevel``);
// null on curves from before it, which show the band's two-sided ends instead.
export function reliabilityAt(curves, t) {
  const time = Number(t);
  if (!hasCurve(curves) || !Number.isFinite(time) || time < 0) return null;
  const x = curves.x;
  if (time > x[x.length - 1]) return { value: null, lower: null, upper: null, beyond: true };
  return {
    value: valueAt(x, curves.sf, time),
    lower: curves.lower ? valueAt(x, curves.lower, time) : null,
    upper: curves.upper ? valueAt(x, curves.upper, time) : null,
    beyond: false,
    bound: curves.life_lower ? valueAt(x, curves.life_lower, time) : null,
  };
}

// The time by which the reliability falls to ``rel`` (a fraction), with the
// band's ends: { value, lower, upper }. The band's lower curve reaches it
// first, so ``lower`` (the design life) is the earlier time. Null ends where
// a curve doesn't reach it on its grid.
// ``lower`` is the life's one-sided lower bound: off the 90% one-sided curve
// (``life_lower``) where the curves carry it, else the band's lower end;
// ``bandLower`` / ``upper`` are the two-sided band's ends.
export function timeAtReliability(curves, rel) {
  if (!hasCurve(curves) || !(rel > 0 && rel < 1)) return null;
  const bandLower = curves.lower ? timeAtValue(curves.x, curves.lower, rel) : null;
  return {
    value: timeAtValue(curves.x, curves.sf, rel),
    lower: curves.life_lower ? timeAtValue(curves.x, curves.life_lower, rel) : bandLower,
    bandLower,
    upper: curves.upper ? timeAtValue(curves.x, curves.upper, rel) : null,
  };
}

// The band's confidence (%) from the curves' alpha (90 when it isn't given).
export const bandLevel = (curves) => {
  const a = Number(curves?.alpha_ci);
  return Number.isFinite(a) && a > 0 && a < 1 ? Math.round((1 - a) * 1000) / 10 : 90;
};

// The usual B-lives off the curve, each with its band's ends.
const B_LIVES = [["B1", 0.01], ["B5", 0.05], ["B10", 0.1], ["B50", 0.5]];
export function bLives(curves) {
  if (!hasCurve(curves)) return [];
  return B_LIVES.map(([label, p]) => ({ label, p, ...timeAtReliability(curves, 1 - p) }));
}

const withUnit = (v, unit) => `${formatNumber(v)}${unit ? ` ${unitInText(unit)}` : ""}`;
const span = (lo, hi) => formatRange(lo, hi);
// A B-life with its one-sided lower bound, in a sentence: "100 hours (at least 80, 90% one-sided)".
const lifeWithBound = (life, level, unit) => formatBound(life.value, { lower: life.lower }, { side: "lower", level, unit: unit ? unitInText(unit) : "", form: "sentence" });

// "90% band 3,210–3,950" (or "≥ 3,210 · 95% one-sided" with only the lower end).
export function bandWords(life, level) {
  if (!life) return "";
  const lo = life.bandLower !== undefined ? life.bandLower : life.lower;
  if (lo != null && life.upper != null) return `${formatNumber(level)}% band ${span(lo, life.upper)}`;
  return lowerBoundWords(life, oneSidedLevel(level));
}

// The band is two-sided, so its lower end alone is a one-sided bound at a
// higher confidence: the lower end of a 90% band is a 95% lower bound.
export const oneSidedLevel = (level) => 100 - (100 - Number(level)) / 2;

// The one-sided level (%) of the life bounds ``timeAtReliability`` gives: 90
// off the curves' one-sided lower curve (the rule for life bounds); a model
// whose curves predate it reads the band's lower end, 95% for a 90% band.
export function lifeBoundLevel(curves) {
  const l = Number(curves?.life_level);
  if (curves?.life_lower && Number.isFinite(l) && l > 0 && l < 1) return Math.round(l * 1000) / 10;
  return oneSidedLevel(bandLevel(curves));
}

// A life's lower bound on a line of its own: "≥ 3,210 · 90% one-sided" ("" with none).
// ``level`` is the one-sided level (%).
export function lowerBoundWords(life, level) {
  return formatBound(null, { lower: life?.lower }, { side: "lower", level });
}

// The life model's mean in the shape the shared mean-life words take.
export function meanAnswer(results) {
  const life = results?.life_model || {};
  const asResult = { distribution_id: life.distribution_id, params: life.params, kind: "distribution" };
  return meanLifeAnswer(asResult, life.mean != null ? { value: life.mean } : null);
}

// ---- The answer line -----------------------------------------------------------

// "8 mm" / "8": the threshold with its unit.
export const thresholdText = (r) =>
  `${formatNumber(r?.threshold, { sig: 4 })}${r?.measurement_unit ? ` ${r.measurement_unit}` : ""}`;

// How many items' fitted lines never get to the threshold (flat, or moving away from it). The fit counts them
// as still running at their last reading.
export const notHeading = (r) => (r?.units || []).filter((u) => u.censored).length;

// How fast an item's own fitted line moves at its last reading (the measurement a unit of time), or null.
export function rateAtLast(u) {
  const { x = [], y = [] } = u?.line || {};
  if (x.length < 2 || !u.scatter?.x?.length) return null;
  const last = Math.max(...u.scatter.x);
  const k = Math.max(1, x.findIndex((v) => v >= last));
  const [dx, dy] = [x[k] - x[k - 1], y[k] - y[k - 1]];
  return dx > 0 && Number.isFinite(dy) ? dy / dx : null;
}

// Its unit: "mm per year", "per year" with no measurement unit, "" with no time unit.
export const rateUnit = (r) => (r?.unit ? [r.measurement_unit, `per ${singularUnit(unitInText(r.unit))}`].filter(Boolean).join(" ") : "");

// When each item gets there, soonest first, those that never do last: [{ id, readings, last, own, time, lower,
// level, rate }]. ``own`` is where its own fitted line reaches the threshold (what the life model is fitted to);
// ``time`` and ``lower`` start from the spread of all the items' paths (null where the readings leave no scatter
// to work a range from).
export function crossingRows(r) {
  const rows = (r?.units || []).map((u) => ({
    id: u.id, readings: u.scatter?.x?.length ?? null, last: u.scatter?.x?.length ? Math.max(...u.scatter.x) : null,
    own: u.censored ? null : u.pseudo_failure_time ?? null,
    time: u.ahead?.time ?? null, lower: u.ahead?.lower ?? null, level: u.ahead?.level ?? null,
    rate: rateAtLast(u),
  }));
  const when = (x) => x.time ?? x.own ?? Infinity;
  return rows.sort((a, b) => (when(a) === when(b) ? 0 : when(a) - when(b)));
}

// A chance worked out by drawing 20,000 paths: "1.3%", "99.8%", and no finer than the draws tell at either end.
export function chanceText(p) {
  if (p == null) return "—";
  if (p < 0.001) return "< 0.1%";
  if (p >= 0.9995) return "> 99.9%";
  return p < 0.1 ? formatPercent(p, { sig: 2 }) : formatPercent(p, { sig: 3 });
}

// The items' times to the threshold as CSV, soonest first, as the Data tab lists them: with a day the times count
// from (``start``), their dates, and with a time asked about (``when``, its words), each one's chance by then.
export function crossingCsvRows(r, { start = "", chances = null, when = "" } = {}) {
  const u = r?.unit ? ` (${unitInText(r.unit)})` : "";
  const day = (t) => dayAt(t, start, r?.unit) || "";
  return [
    ["Item", `Best estimate${u}`, `At least (${LEVEL_TEXT} one-sided)${u}`, `Its own line${u}`, `Last read at${u}`, "Readings",
      `Rate at the last reading${rateUnit(r) ? ` (${rateUnit(r)})` : ""}`,
      ...(start ? ["Best estimate (date)", `At least (${LEVEL_TEXT} one-sided) (date)`] : []), ...(chances ? [`Chance by ${when}`] : [])],
    ...crossingRows(r).map((x) => [x.id, x.time ?? "", x.lower ?? "", x.own ?? "never reaches it", x.last ?? "", x.readings ?? "", x.rate ?? "",
      ...(start ? [day(x.time), day(x.lower)] : []), ...(chances ? [chances[x.id] ?? ""] : [])]),
  ];
}

// "SP-03, SP-05 and 4 more" for a list of items.
export const itemList = (ids, n = 6) => (ids.length > n ? `${ids.slice(0, n).join(", ")} and ${ids.length - n} more` : ids.join(", "));

// "SP-06 at 8 years (12.28 mm), …": the readings the model was fitted without ("" when none). The dataset
// still has them.
export const leftOutWords = (r) => itemList((r?.left_out || []).map((x) => readingLeftOut(x, {
  time: r.unit ? unitInText(r.unit) : "", value: r.measurement_unit })), 12);

// The items and readings: "6 items, 48 readings" (", 1 never reaches the
// threshold" when some don't).
export function itemsWords(r) {
  const units = r?.units || [];
  const n = r?.n_units ?? units.length;
  if (!n) return null;
  const parts = [`${formatCount(Number(n))} item${n === 1 ? "" : "s"}`];
  if (r?.n_measurements != null) parts.push(`${formatCount(Number(r.n_measurements))} readings`);
  const never = notHeading(r);
  if (r?.left_out?.length) parts.push(`${formatCount(r.left_out.length)} left out`);
  if (never) parts.push(`${never} not heading to the threshold`);
  return parts.join(", ");
}

// The three or four numbers that answer "what does this model say?".
// ---- A wear process (gamma or Wiener) ---------------------------------------

// Its kind in two words: "Gamma wear", "Wiener wear".
export const processLabel = (r) => (r?.process === "wiener" ? "Wiener wear" : "Gamma wear");

// A B-life row of a wear process ({ p, value, lower?, level? }) by its share: 0.1 is B10.
export function processBLife(results, p) {
  return (results?.life?.b_lives || []).find((b) => Math.abs(b.p - p) < 1e-9) || null;
}

// B10 in the answer line is for an item with no readings yet, drawn from the whole population. The items the
// model was fitted to have times of their own, which can all be later.
const NEW_ITEM = "a new item's B10";

// The answer line: the process to its limit, B10 with its 90% one-sided lower bound, the mean life.
export function processAnswer(r, saved = null) {
  const parts = [`${processLabel(r)} to ${thresholdText(r)}`];
  const b10 = processBLife(r, 0.1);
  if (b10?.value != null) {
    parts.push(`${NEW_ITEM} ${lifeWithBound(b10, b10.level || 0.9, r.unit)}`);
  }
  if (r.life?.mean != null) parts.push(`mean ${withUnit(r.life.mean, r.unit)}`);
  if (saved) parts.push(saved);
  return parts;
}

// The answer line. The items it was fitted to come before a new one's life: they are what the readings are of.
// ``timeZero``: the day their times count from, for the first one's date.
export function degradationAnswer(results, { saved = null, timeZero = "" } = {}) {
  const r = results || {};
  if (r.model_type === "process") return processAnswer(r, saved);
  const parts = [];
  const add = (p) => p && parts.push(p);
  add(r.path_model?.name && `${r.path_model.name} path to ${thresholdText(r)}`);
  const [first] = crossingRows(r);
  const at = first?.time ?? first?.own;
  if (at != null) {
    add([`first item, ${first.id}: ${lifeWithBound({ value: at, lower: first.lower }, 0.9, r.unit)}`, dateText(at, timeZero, r.unit)].filter(Boolean).join(", "));
  }
  add(r.life_model?.distribution && `${r.life_model.distribution} life`);
  const curves = curvesOf(r);
  const b10 = timeAtReliability(curves, 0.9);
  if (b10?.value != null) {
    add(`${NEW_ITEM} ${lifeWithBound(b10, lifeBoundLevel(curves), r.unit)}`);
    // SurPyval's caveat on the population covariance (CMA-J08): the bound is marked where it is stated.
    if (r.bounds_caveat) add("life bounds unreliable: the readings scatter too much");
  }
  const mean = meanAnswer(r);
  if (mean.kind === "mean") add(`mean ${withUnit(mean.value, r.unit)}`);
  add(itemsWords(r));
  add(saved);
  return parts.filter(Boolean);
}

// ---- The path ----------------------------------------------------------------

// Each path shape's formula (SurPyval's), with t for time.
export const PATH_FORMULAS = {
  linear: "a + b·t",
  exponential: "a·exp(b·t)",
  power: "a·t^b",
  logarithmic: "a + b·ln(t)",
  "lloyd-lipow": "a − b/t",
  quadratic: "a + b·t + c·t²",
  gompertz: "a·exp(−b·exp(−c·t))",
  "offset-exponential": "a + b·exp(c·t)",
  "michaelis-menten": "a·t/(b + t)",
};

// The population's mean path parameters by name: [{ name, value }].
export function pathParams(r) {
  const values = r?.path_param_mean || [];
  const names = r?.path_model?.param_names || [];
  return values.map((value, i) => ({ name: names[i] || "abcdefgh"[i] || `p${i + 1}`, value }));
}

export const POPULATION_METHODS = {
  moments: "two-stage moments (Lu–Meeker)",
  reml: "restricted maximum likelihood (REML)",
};

// ---- Diagnostics ---------------------------------------------------------------

// Do the two routes to a life agree? The median the path model itself
// implies (its paths drawn from the fitted population, each run to the
// threshold) against the median of the life model fitted to the items'
// crossing times: both medians and the gap between them, labelled.
export function routesCheck(induced, unit = "") {
  const a = Number(induced?.median);
  const b = Number(induced?.life_median);
  if (!induced?.available || !Number.isFinite(a) || !Number.isFinite(b) || b <= 0) return null;
  const gap = Math.abs(a - b) / b;
  const pct = formatPercent(gap, { sig: 2 });
  const words = `Median by the path model: ${withUnit(a, unit)} · by the crossing times: ${withUnit(b, unit)} · gap: ${pct}`;
  return { gap, words };
}

// Which path shape fits the readings best? The comparison by AICc, as the
// shared comparison rows (lowest first) and the lowest one named.
export function pathRanking(r) {
  if (!hasPathRanking(r)) return null;
  const candidates = r.path_selection.map((c) => ({ id: c.id, name: c.name, aic_c: c.aicc, not_fitted: c.not_fitted || null }));
  const rows = compareRows(candidates, "aic_c", r.path_model?.id);
  if (!rows.length) return null;
  // Shapes with no score (not defined at t ≤ 0, or not fitted to every item) are listed as not compared,
  // never ranked as 0 (CMA-J03, CMA-J06).
  const scored = new Set(rows.map((x) => x.id));
  const notCompared = candidates.filter((c) => !scored.has(c.id))
    .map((c) => ({ id: c.id, name: c.name, value: null, delta: null, current: c.id === r.path_model?.id,
                   notFitted: c.not_fitted || "no score" }));
  // Shapes left out of Best because a path turns back before the threshold (CMA-J01): said on their row,
  // and the line names the one used and the rule it was picked by.
  const leftOut = Object.fromEntries((r.path_choice?.left_out || []).map((x) => [x.id, x.items || []]));
  const all = [...rows, ...notCompared].map((row) => (leftOut[row.id] ? { ...row, turnsBack: leftOut[row.id] } : row));
  let words = bestFitSentence(rows, "AICc", { glossed: false });
  const used = rows.find((x) => x.current);
  if (used && rows[0] && !rows[0].current) {
    words += r.path_choice?.left_out?.length
      ? ` Used: ${used.name}, the lowest whose paths keep heading to the threshold.`
      : ` Used: ${used.name} (chosen when fitting).`;
  }
  if (r.path_choice?.flagged?.length) {
    words += ` Every shape's path turns back before the threshold for ${r.path_choice.flagged.join(", ")}.`;
  }
  return { rows: all, words };
}

// Do the readings scatter evenly about each path? Each reading's residual
// against the readings' own scatter (σ, the fit's measurement standard
// deviation): how many sit more than 2.5 σ from their item's path.
export const SCATTER_LIMIT = 2.5;
export function scatterCheck(r) {
  if (!hasResiduals(r)) return null;
  const all = (r.units || []).flatMap((u) => u.residuals).filter((v) => v != null && Number.isFinite(v));
  if (!all.length) return null;
  const v = Number(r.measurement_var);
  const sigma = Number.isFinite(v) && v > 0 ? Math.sqrt(v) : null;
  const mu = r.measurement_unit ? ` ${r.measurement_unit}` : "";
  if (!sigma) {
    return { sigma: null, odd: 0, n: all.length,
             words: "Measurement scatter σ: 0 (the paths run through every reading)." };
  }
  const odd = all.filter((e) => Math.abs(e) > SCATTER_LIMIT * sigma).length;
  const s = `σ = ${formatNumber(sigma)}${mu}`;
  return {
    sigma, odd, n: all.length,
    words: `Readings beyond ${SCATTER_LIMIT} σ of their item's path: ${odd} of ${all.length} (${s}).`,
  };
}

// How the path shape was chosen, for "How it was fitted" (CMA-J03): by the rule the AICc ranking
// shows. Best by AICc, unless a lower-scoring shape's path turned back before the threshold.
export function pathChosenText(r) {
  if (r?.path_choice?.too_few) {
    return `the only shape ${r.path_choice.too_few === 2 ? "two" : "so few"} readings an item can settle; with more, the shapes are compared`;
  }
  const many = (r?.path_selection || []).filter((c) => c.aicc != null && Number.isFinite(Number(c.aicc))).length > 1;
  if (!many) return "chosen when fitting";
  const left = r?.path_choice?.left_out || [];
  if (left.length) {
    return `the lowest AICc of the path shapes whose paths keep heading to the threshold (${left.map((x) => x.name).join(", ")}`
      + ` left out: ${left.length === 1 ? "its path turns" : "their paths turn"} back before the threshold for ${[...new Set(left.flatMap((x) => x.items || []))].join(", ")})`;
  }
  const lowest = (r.path_selection || []).find((c) => c.aicc != null && Number.isFinite(Number(c.aicc)));
  return lowest && lowest.id === r.path_model?.id ? "the lowest AICc of the path shapes" : "chosen when fitting";
}

