import Select from "./Select.jsx";
import Modal from "./Modal.jsx";
import Button from "./ui/Button.jsx";
import { withUnit } from "./stressName.js";
import CiNote from "./CiNote.jsx";
import Panel from "./Panel.jsx";
import StressStrength from "./StressStrength.jsx";
import { extraParamView, paramLabel as sharedParamLabel } from "../paramLabels.js";
import { paramBound } from "./calcRail.js";
import "./CalcRail.css";
import { useEffect, useRef, useState } from "react";
import Plot from "./Plot.jsx";
import { COLORWAY, bandPair, pointMarker, referenceShape, legendBg, withAlpha } from "../plotTheme.js";
import { confidenceAt, evaluateAt, lifeAt } from "../api.js";
import { formatDecimals, formatNumber, formatRange, roundSig } from "../format.js";
import { calendarUnit } from "../friendlyTime.js";
import { csvFileName } from "../csv.js";
import { curveCsvRows, paramsCsvRows } from "../modelCsv.js";
import CsvButton from "./CsvButton.jsx";
import PercentField from "./PercentField.jsx";
import { readPercents } from "../percentForms.js";
import { AUTO_BOUND, boundOptions, effectiveBound } from "../levels.js";
import { STARTING_WORDS, boundWords, checkTime, perUnit, precisePercent, startingTime, timeAtValue, timeInWords, windowWords } from "../lifeResults.js";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import CalcAgeChart from "./CalcAgeChart.jsx";
import Chip from "./ui/Chip.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import ExtrapolationNote from "./ui/ExtrapolationNote.jsx";
import { covariateExtrapolation, covariateInputsText, timeExtrapolation } from "../extrapolation.js";
import { unitInText } from "./unitText.js";
import { applyAnswer, autoRangeEnd, curveIsCurrent, markPending, nearRangeEnd, nextCombinationValues, requestKey, startNote, startValues } from "../calcSeries.js";
import { answerFor, exactBound, exactKey, exactTimes, exactValues, timeAnswerFor } from "../calcExact.js";
import { SPREAD_LABEL, spreadCurves, spreadRangeText, spreadTime, spreadWords } from "../rateSpread.js";
import { CONDITIONAL_BOUNDED, conditionalOn, reliabilityBoundFor } from "../calcConditional.js";
import Callout, { InlineError } from "./ui/Callout.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import Swatch from "./ui/Swatch.jsx";

import Card from "./ui/Card.jsx";
// The calculator's inputs (covariate combinations, active function, evaluation
// time, conditional age) live in the parent (ResultView) so they survive tab
// switches — the tab body unmounts when you leave it. This builds the initial
// state for a set of fitted functions. ``times`` are the fit's failure times
// (the probability plot's points): "At a time" starts inside the data.
export function initCalcState(functions, times = null, bases = {}) {
  const covariates = functions?.covariates || [];
  const hasCov = covariates.length > 0 && !!functions?.evaluate_path;
  const values = hasCov ? startValues(covariates, bases) : null;
  const moved = hasCov && covariates.some((c) => String(values[c.name]) !== String(c.default));
  const start = startingTime(functions?.curves, times);
  return {
    series: functions ? [{ id: 0, values, curves: functions.curves, error: null, ...(moved ? { stale: true } : {}) }] : [],
    active: "sf",
    // A round time inside the data (310, not 307.4): only the starting input,
    // and the words beside it say where it came from until it is changed.
    t: start.t,
    tStart: start.t,
    // The B10 read off the stored curves is not this combination's once it starts elsewhere.
    tFrom: moved && start.from === "b10" ? null : start.from,
    condAge: "", // conditional survival age s
    xMin: "", // blank = auto-range from the data
    xMax: "",
    // Confidence bounds config + the last-fetched band of each series, by its
    // id (keyed to avoid refetching): a regression model has one per
    // covariate combination (#54). 90% one-sided on the safe side by default:
    // lower on reliability and lives, upper on a chance of failing (#288).
    ci: { level: 90, bound: AUTO_BOUND, bands: {} },
    // "value": a function at a time; "time": the time at a reliability (#288);
    // "remaining": the mean remaining life of a unit that has survived to an age.
    mode: "value",
    rTarget: 90, // %, for the time at a reliability
    tar: { key: null, data: null, error: null }, // last-fetched time at reliability
  };
}

// Distinct colours for covariate-combination series, in the theme's order.
const COLORS = COLORWAY;
// A series colour as a light band fill (the theme's band opacity, 12%).
const tint = (colour) => withAlpha(colour, 0.12);
const MAX_SERIES = 6;
// The usual B-lives, one click each in "Time at reliability": [R %, label].
const B_LIVES = [[99, "B1"], [95, "B5"], [90, "B10"], [50, "B50"]];

// Linear interpolation of y at xq from the (x, y) grid; null y points are
// treated as gaps. Returns null outside the grid or across a gap. For drawing
// only (the conditional curves, a marker): every number shown is the model's
// own value at the time typed (calcExact.js), except where the model can't be
// asked, and then it is marked "≈".
function interp(x, y, xq) {
  if (!x || !y || xq < x[0] || xq > x[x.length - 1]) return null;
  for (let i = 1; i < x.length; i++) {
    if (xq <= x[i]) {
      const y0 = y[i - 1];
      const y1 = y[i];
      if (y0 == null || y1 == null) return null;
      const x0 = x[i - 1];
      const x1 = x[i];
      const f = x1 === x0 ? 0 : (xq - x0) / (x1 - x0);
      return y0 + f * (y1 - y0);
    }
  }
  return null;
}

// The five functions by their plain names (#313). ``lead`` starts the answer
// sentence; probabilities read as percentages.
const FUNCTIONS = {
  sf: { label: "Reliability R(t)", axis: "Reliability, R(t)", pct: true },
  ff: { label: "Probability of failure F(t)", axis: "Probability of failure, F(t)", pct: true },
  hf: { label: "Hazard rate", axis: "Hazard rate, h(t)", rate: true },
  Hf: { label: "Cumulative hazard", axis: "Cumulative hazard, H(t)" },
  df: { label: "Density", axis: "Density, f(t)", rate: true },
};
const fnLabel = (id, meta) => FUNCTIONS[id]?.label || meta.find((m) => m.id === id)?.label || id;

// A value of function ``id``: a probability as a percentage that keeps its
// decimals near 0% and 100% (99.82%, never a rounded "100%"); a hazard or a
// density with its unit ("per month") when ``unit`` is given.
const fmtFn = (id, v, unit = null) => {
  if (v == null) return "—";
  if (FUNCTIONS[id]?.pct) return precisePercent(v);
  const per = FUNCTIONS[id]?.rate ? perUnit(unit) : "";
  return `${formatNumber(v, { sig: 4 })}${per ? ` ${per}` : ""}`;
};

// Condition a set of curves on having already survived to age s: the time axis
// becomes additional time t (= x - s) and each function is recomputed as the
// conditional version — R(t|s)=R(s+t)/R(s), f(t|s)=f(s+t)/R(s), h(t|s)=h(s+t),
// H(t|s)=H(s+t)-H(s).
function conditionalize(curves, s) {
  const { x } = curves;
  const sfAtS = interp(x, curves.sf, s);
  const HfAtS = interp(x, curves.Hf, s);
  const out = { x: [], sf: [], ff: [], hf: [], Hf: [], df: [] };
  if (sfAtS == null || sfAtS <= 0) return out;
  for (let i = 0; i < x.length; i++) {
    if (x[i] < s) continue;
    out.x.push(x[i] - s);
    const sf = curves.sf?.[i] == null ? null : curves.sf[i] / sfAtS;
    out.sf.push(sf);
    out.ff.push(sf == null ? null : 1 - sf);
    out.hf.push(curves.hf ? curves.hf[i] : null);
    out.Hf.push(
      curves.Hf?.[i] != null && HfAtS != null ? curves.Hf[i] - HfAtS : null
    );
    out.df.push(curves.df?.[i] != null ? curves.df[i] / sfAtS : null);
  }
  return out;
}

// A numeric covariate's unit for its box, unless its name already says it ("Load (kN)").
const covUnit = (c) => (c.unit && withUnit(c.name, c.unit) !== c.name ? c.unit : null);

// The covariate-combination editor: one row per combination, each a set of
// covariate value inputs. Shared by the side rail (narrow, stacked) and the
// "more" modal (wide). Each edit re-evaluates its combination on the backend.
function CovariateCombos({ series, covariates, onUpdate, onRemove, onAdd, canAdd }) {
  return (
    <>
      {series.map((s, i) => (
        <div className="combo-row" key={s.id}>
          <Swatch color={COLORS[i % COLORS.length]} />
          <div className="cluster items-stretch gap-3">
            {covariates.map((c) => (
              <Field size="compact" key={c.name}
                     label={c.stratum ? `${c.name} (stratum)` : c.type === "category" ? withUnit(c.name, c.unit) : c.name}>
                {c.type === "category" ? (
                  <Select
                    ariaLabel={`${c.name}, combination ${i + 1}`}
                    value={s.values[c.name]}
                    onChange={(v) => onUpdate(s.id, c.name, v)}
                    options={c.options}
                  />
                ) : (
                  <QuantityInput
                    label={`${c.name}, combination ${i + 1}`}
                    suffix={covUnit(c)}
                    value={s.values[c.name]}
                    onChange={(v) => onUpdate(s.id, c.name, v)}
                  />
                )}
              </Field>
            ))}
          </div>
          {s.error && <InlineError as="span">{s.error}</InlineError>}
          {series.length > 1 && (
            <button
              className="combo-remove"
              onClick={() => onRemove(s.id)}
              aria-label="Remove combination"
              title="Remove combination"
            >
              ×
            </button>
          )}
        </div>
      ))}
      {canAdd && (
        <button className="secondary combo-add" onClick={onAdd}>
          + Add combination
        </button>
      )}
    </>
  );
}

// The covariates as one compact row above the chart: the first combination's
// values typed in place; with several combinations, each as a chip (its
// colour and values), edited in the larger view.
function CovariateRow({ series, covariates, onUpdate, onAdd, canAdd, onEdit, labelOf, note = null }) {
  const multi = series.length > 1;
  const first = series[0];
  return (
    <div className="calc-cov-row" role="group" aria-label="Covariates">
      <span className="calc-cov-row-label">{multi ? "Combinations" : "At"}</span>
      {multi ? (
        <span className="calc-cov-combos">
          {series.map((s, i) => (
            <Chip key={s.id} dot={COLORS[i % COLORS.length]} onClick={onEdit} title="Edit the combinations">
              {labelOf(s)}
            </Chip>
          ))}
        </span>
      ) : first && covariates.map((c) => (
        <Field size="compact" key={c.name}
               label={c.stratum ? `${c.name} (stratum)` : c.type === "category" ? withUnit(c.name, c.unit) : c.name}>
          {c.type === "category" ? (
            <Select ariaLabel={c.name} value={first.values[c.name]} onChange={(v) => onUpdate(first.id, c.name, v)} options={c.options} />
          ) : (
            <QuantityInput suffix={covUnit(c)} value={first.values[c.name]}
                           onChange={(v) => onUpdate(first.id, c.name, v)} />
          )}
        </Field>
      ))}
      <span className="calc-cov-actions">
        {multi && (
          <button type="button" className="secondary sm" onClick={onEdit} aria-haspopup="dialog">Edit ✎</button>
        )}
        {canAdd && (
          <button type="button" className="secondary sm" onClick={multi ? onAdd : () => { onAdd(); onEdit(); }}
                  title="Overlay the curve at other covariate values">
            + Compare another
          </button>
        )}
      </span>
      {series.map((s) => s.error && <InlineError as="span" key={s.id}>{s.error}</InlineError>)}
      {note && <span className="calc-cov-note text-muted xs">{note}</span>}
    </div>
  );
}


// Calculator tab: chart any of the reliability functions and read them off at a
// chosen t. For regression models you can add several covariate combinations,
// each re-evaluated by the backend and overlaid on the chart. ``fill``: the
// chart fills the tab's height (the model page's frame).
// `stressStrengthParams`: the open model's fitted parameters, for the Stress-strength card's own row by age.
// `extras`: what a model from parameters has beside them (a share that can ever fail, an offset).
// `paramLabel(p)`: a parameter's on-screen label; without it, the shared label for `distribution`
// (paramLabels.js: "Scale η (hours)", "Shape β"), never SurPyval's raw name.
export default function Calculator({ functions, unit, params, state, setState, nextIdRef, name = null,
                                     paramLabel = null, extras = [], rates = [], exactRate = false, distribution = null, fill = false, ciLabel = "90%", ciNote = null,
                                     credible = false, spread = null, bases = {}, dataRange = null,
                                     stressStrengthId = null, stressStrengthParams = [], sourceWords = null }) {
  const { meta, evaluate_path: evaluatePath } = functions;
  const labelOfParam = (p) => (paramLabel ? paramLabel(p) : sharedParamLabel(distribution, p.name, unit));
  const tLabel = unit ? `t (${unitInText(unit)})` : "t";
  const covariates = functions.covariates || [];
  const hasCov = covariates.length > 0 && !!evaluatePath;

  const defaults = () => startValues(covariates, bases);

  // The axes dialog and the covariate combinations' larger view (local UI only).
  const [covModal, setCovModal] = useState(false);
  const [axisOpen, setAxisOpen] = useState(false);

  // State is owned by the parent so it persists across tab switches.
  const { series, t, condAge: condInput, ci, xMin, xMax } = state;
  const mode = state.mode || "value";
  const timeMode = mode === "time";
  // The mean remaining life at an age: the age is the survived-to box, and the chart the reliability from there.
  const remainMode = mode === "remaining";
  const rTarget = state.rTarget ?? 90;
  // The time at a reliability reads the reliability curve, unconditioned.
  const active = timeMode || remainMode ? "sf" : state.active;
  const condAge = timeMode ? "" : condInput;
  const setSeries = (updater) =>
    setState((st) => ({
      ...st,
      series: typeof updater === "function" ? updater(st.series) : updater,
    }));
  const setActive = (v) => setState((st) => ({ ...st, active: v }));
  const setT = (v) => setState((st) => ({ ...st, t: v }));
  const setCondAge = (v) => setState((st) => ({ ...st, condAge: v }));
  const setXMin = (v) => setState((st) => ({ ...st, xMin: v }));
  const setXMax = (v) => setState((st) => ({ ...st, xMax: v }));
  const setCi = (patch) => setState((st) => ({ ...st, ci: { ...st.ci, ...patch } }));
  const setMode = (v) => setState((st) => ({ ...st, mode: v }));
  const setRTarget = (v) => setState((st) => ({ ...st, rTarget: v }));
  const setTar = (v) => setState((st) => ({ ...st, tar: v }));

  // Manual x-axis limits (blank/invalid = auto). When set — and the model can
  // be re-evaluated — the curves and confidence band are recomputed over the
  // new range so the lines extend (or refine) to the chosen limits, not just
  // clip the view.
  const x = functions.curves.x;
  // The times as typed, checked: blank is not zero, a negative time is
  // refused with a message beside its box, and a time may carry a unit ("1
  // year"), converted to the model's by the app's calendar convention.
  const example = x.length ? roundSig(x[Math.floor(x.length / 2)], 2) : null;
  const tCheck = checkTime(t, { example, unit });
  const condCheck = checkTime(condInput, { optional: true, unit });
  const tNum = tCheck.ok && !remainMode ? tCheck.value : null;

  const xLoNum = xMin !== "" && !Number.isNaN(Number(xMin)) ? Number(xMin) : null;
  const xHiNum = xMax !== "" && !Number.isNaN(Number(xMax)) ? Number(xMax) : null;
  const manualX = xLoNum != null || xHiNum != null;
  // A time past the end of the curves (they stop at the 99% life) is still answered: the curves are
  // worked out again out to just beyond it, rather than the answer reading "—".
  const autoHi = manualX ? null : autoRangeEnd(functions, timeMode || tNum == null ? null : tNum + (condCheck.ok ? condCheck.value : 0));
  // An age typed near the start of the curves: the chart stops soon after it, so the answer isn't a dot in its corner.
  // The time it opened with isn't one that was asked, and "Whole curve" brings the rest back.
  const nearHi = manualX || timeMode || !(condCheck.ok && !condCheck.value) || String(t) === String(state.tStart) ? null
    : nearRangeEnd(functions, tNum);
  const near = nearHi != null && !state.wholeCurve;
  const effHi = xHiNum ?? (near ? nearHi : autoHi);
  const evalRange = manualX ? { xMin: xLoNum, xMax: xHiNum } : effHi != null ? { xMin: null, xMax: effHi } : undefined;
  // The axis now, beside its button: "Auto", or the range that's set.
  const axisUnit = unit ? ` ${unitInText(unit)}` : "";
  const axisWords = near ? `0 to ${formatNumber(nearHi)}${axisUnit}, around the age asked` : !manualX ? "Auto"
    : `${xLoNum != null ? formatNumber(xLoNum) : "auto"} to ${xHiNum != null ? formatNumber(xHiNum) : "auto"}${axisUnit}`;

  // Confidence bounds — plain, discrete and non-parametric models, and a
  // parametric regression model at each covariate combination (#54); Cox PH
  // has none (``bands_note`` says why). Computed by SurPyval's cb() on demand.
  const confidencePath = functions.confidence_path;
  // Percentages typed as 90 (percent.js): 0.9 is asked about, not taken as 0.9%.
  const pcts = readPercents("calculator", { reliability: String(rTarget ?? ""), level: String(ci.level ?? "") });
  const ciOk = pcts.checks.level.state === "ok";
  const ciLevel = ciOk ? pcts.checks.level.percent : Number(ci.level);
  const ciValid = confidencePath && ciOk;
  const ciAlpha = 1 - ciLevel / 100;
  // The bound on the function shown: the user's choice, or the rule's side.
  const bound = effectiveBound(ci.bound, active);
  const bands = ci.bands || {};
  const banded = hasCov ? series : series.slice(0, 1);
  const bandValues = JSON.stringify(banded.map((s) => [s.id, hasCov ? s.values : null]));
  const setBand = (id, value) =>
    setState((st) => ({ ...st, ci: { ...st.ci, bands: { ...(st.ci.bands || {}), [id]: value } } }));
  useEffect(() => {
    if (!ciValid || bound === "none") return undefined;
    const timers = banded.map((s) => {
      const wantKey = `${active}|${ciAlpha}|${bound}|${xLoNum}|${effHi}|${hasCov ? JSON.stringify(s.values) : ""}`;
      const have = bands[s.id];
      if (have?.key === wantKey && (have.data || have.error)) return null; // already have this band
      // Debounced so typing a level (or a covariate) doesn't spam the backend.
      return setTimeout(() => {
        confidenceAt(confidencePath, {
          on: active, alpha_ci: ciAlpha, bound, ...(hasCov ? { values: s.values } : {}),
        }, evalRange)
          .then((res) => setBand(s.id, { key: wantKey, data: res, error: null }))
          .catch((err) => setBand(s.id, { key: wantKey, data: null, error: err.message }));
      }, 300);
    });
    return () => timers.forEach((id) => id && clearTimeout(id));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ciValid, active, ciAlpha, bound, confidencePath, xLoNum, effHi, bandValues]);
  // No error left over from a level that has since been changed to a bad one.
  const bandError = ciValid ? banded.map((s) => bands[s.id]?.error).find(Boolean) : null;
  // A band the server withheld (a cure fit that can't carry its uncertainty) says why.
  const bandNote = ciValid && !bandError ? banded.map((s) => bands[s.id]?.data?.bounds_note).find(Boolean) : null;

  // Time at a reliability (#288): the model's own quantile and its bound(s)
  // from the life path; without one (regression, or parameters only), read
  // off the curve, with no bound.
  const lifePath = functions.life_path;
  const rValid = pcts.checks.reliability.state === "ok";
  const rNum = rValid ? pcts.checks.reliability.percent : Number(rTarget);
  const tarBound = ci.bound === "none" ? "lower" : effectiveBound(ci.bound, "time");
  // A regression model's time is the first combination's (#54).
  const tarCovariates = hasCov ? series[0]?.values : null;
  const tarKey = `${rNum}|${ciLevel}|${tarBound}|${tarCovariates ? JSON.stringify(tarCovariates) : ""}`;
  const tar = state.tar || {};
  useEffect(() => {
    if (!timeMode || !lifePath || !rValid || !ciOk) return undefined;
    if (tar.key === tarKey && (tar.data || tar.error)) return undefined;
    const id = setTimeout(() => {
      lifeAt(lifePath, {
        reliability: [rNum / 100], confidence: ciLevel / 100, bound: tarBound,
        ...(tarCovariates ? { covariates: tarCovariates } : {}),
      })
        .then((res) => setTar({ key: tarKey, data: res, error: null }))
        .catch((err) => setTar({ key: tarKey, data: null, error: err.message }));
    }, 300);
    return () => clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [timeMode, lifePath, tarKey, rValid]);

  // Several covariate combinations: each one's time and bound from the life
  // path too, so the table keeps the bounds a single combination shows.
  const tars = state.tars || {};
  const tarKeyOf = (s) => `${rNum}|${ciLevel}|${tarBound}|${JSON.stringify(s.values || {})}`;
  const seriesValues = JSON.stringify(series.map((s) => [s.id, s.values]));
  useEffect(() => {
    if (!timeMode || !lifePath || !rValid || !ciOk || !hasCov || series.length < 2) return undefined;
    const timers = series.map((s) => {
      const key = tarKeyOf(s);
      const have = tars[s.id];
      if (have?.key === key && (have.data || have.error)) return null;
      return setTimeout(() => {
        const put = (v) => setState((st) => ({ ...st, tars: { ...(st.tars || {}), [s.id]: v } }));
        lifeAt(lifePath, {
          reliability: [rNum / 100], confidence: ciLevel / 100, bound: tarBound, covariates: s.values,
        })
          .then((res) => put({ key, data: res, error: null }))
          .catch((err) => put({ key, data: null, error: err.message }));
      }, 300);
    });
    return () => timers.forEach((id) => id && clearTimeout(id));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [timeMode, lifePath, rValid, ciOk, hasCov, seriesValues, rNum, ciLevel, tarBound]);
  const tarOf = (s) => (tars[s.id]?.key === tarKeyOf(s) ? tars[s.id]?.data?.points?.[0] : null);

  // A survived age typed badly counts as none (its box says why).
  const cond = timeMode || !condCheck.ok ? 0 : condCheck.value;
  const sLabel = timeInWords(cond, unit);
  // The ages the further time covers, "2,610 → 3,050 hours": shown beside the answer.
  const ageWindow = cond > 0 && tCheck.ok ? windowWords(cond, tCheck.value, unit) : null;
  const view = (curves) => (cond > 0 && curves ? conditionalize(curves, cond) : curves);
  const xMaxView = cond > 0 ? x[x.length - 1] - cond : x[x.length - 1];

  // The answer at exactly the time typed, asked of the model (calcExact.js): each
  // function's value per series, and the bound on the active one. The grid only
  // draws: read off it, a steep early curve's value and bound came out wrong.
  const canAsk = !!evaluatePath;
  // The same further time from each age now, drawn instead of the curve from this one (CalcAgeChart.jsx).
  const canByAge = canAsk && !timeMode && !remainMode && cond > 0 && tNum > 0 && (active === "sf" || active === "ff");
  const byAge = canByAge && state.over === "age";
  const askTimes = !timeMode && !remainMode && Number.isFinite(cond) && cond >= 0 ? exactTimes(tNum, cond) : null;
  const exact = state.exact || {};
  const exactKeyOf = (s) => exactKey(s?.values, tNum, cond);
  const exactWanted = JSON.stringify(series.map((s) => [s.id, exactKeyOf(s)]));
  // The key each series waits for: an answer that arrives late, for a time since changed, is dropped.
  const exactWant = useRef({});
  useEffect(() => {
    if (!canAsk || !askTimes) return undefined;
    const timers = series.map((s) => {
      const key = exactKeyOf(s);
      exactWant.current[s.id] = key;
      const have = exact[s.id];
      if (have?.key === key && (have.data || have.error)) return null;
      return setTimeout(() => {
        const put = (v) => exactWant.current[s.id] === key
          && setState((st) => ({ ...st, exact: { ...(st.exact || {}), [s.id]: v } }));
        evaluateAt(evaluatePath, s.values || {}, { at: askTimes })
          .then((res) => put({ key, data: exactValues(res.curves, cond), error: null }))
          .catch((err) => put({ key, data: null, error: err.message }));
      }, 300);
    });
    return () => timers.forEach((id) => id && clearTimeout(id));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [canAsk, evaluatePath, exactWanted, timeMode]);

  // The bound at exactly that time (the first series). Given a survived age s, the hazard over a
  // further t is the hazard at s + t, so its bound is the one there; the other functions given an
  // age are bounded below (condBand).
  const ptAt = tNum != null ? tNum + (cond > 0 ? cond : 0) : null;
  const ptBandKey = `${active}|${ciAlpha}|${bound}|${ptAt}|${hasCov ? JSON.stringify(series[0]?.values) : ""}`;
  const wantPtBand = ciValid && bound !== "none" && ci.bound !== "none" && tNum != null
    && (cond === 0 || active === "hf") && !timeMode && !remainMode && !!series[0];
  const ptBand = state.ptBand || {};
  const ptWant = useRef(null);
  useEffect(() => {
    if (!wantPtBand) return undefined;
    ptWant.current = ptBandKey;
    if (ptBand.key === ptBandKey && (ptBand.data || ptBand.error)) return undefined;
    const id = setTimeout(() => {
      const put = (v) => ptWant.current === ptBandKey && setState((st) => ({ ...st, ptBand: v }));
      confidenceAt(confidencePath, {
        on: active, alpha_ci: ciAlpha, bound, ...(hasCov ? { values: series[0].values } : {}),
      }, { at: [ptAt] })
        .then((res) => put({ key: ptBandKey, data: exactBound(res), error: null }))
        .catch((err) => put({ key: ptBandKey, data: null, error: err.message }));
    }, 300);
    return () => clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wantPtBand, ptBandKey, confidencePath]);

  // Given a survived age: the bound on the reliability over the further time, R(t | s), worked out
  // by the server (life path, "conditional"), and read as F or H the other way round (calcConditional.js).
  const condCov = hasCov ? series[0]?.values : null;
  const condBound = reliabilityBoundFor(active, bound);
  const condKey = `${active}|${ciLevel}|${condBound}|${tNum}|${cond}|${condCov ? JSON.stringify(condCov) : ""}`;
  const wantCond = !!lifePath && ciOk && ci.bound !== "none" && bound !== "none" && tNum != null && cond > 0
    && !timeMode && !remainMode && CONDITIONAL_BOUNDED.includes(active) && !!series[0];
  const condBand = state.condBand || {};
  const condWant = useRef(null);
  useEffect(() => {
    if (!wantCond) return undefined;
    condWant.current = condKey;
    if (condBand.key === condKey && (condBand.data || condBand.error)) return undefined;
    const id = setTimeout(() => {
      const put = (v) => condWant.current === condKey && setState((st) => ({ ...st, condBand: v }));
      lifeAt(lifePath, {
        conditional: { further: [tNum], given: cond, bound: condBound }, confidence: ciLevel / 100,
        ...(condCov ? { covariates: condCov } : {}),
      })
        .then((res) => put({ key: condKey, data: res, error: null }))
        .catch((err) => put({ key: condKey, data: null, error: err.message }));
    }, 300);
    return () => clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wantCond, condKey, lifePath]);
  const condData = wantCond && condBand.key === condKey ? condBand.data : null;
  const condPoint = condData ? conditionalOn(active, condData.points?.[0]) : null;

  // The mean remaining life of a unit that has survived to the age typed, with its bound (a life:
  // one-sided lower by the rule), from the server (life path, "remaining").
  const remBound = ci.bound === "none" ? "lower" : effectiveBound(ci.bound, "time");
  const remKey = `${cond}|${ciLevel}|${remBound}|${condCov ? JSON.stringify(condCov) : ""}`;
  const wantRem = remainMode && !!lifePath && ciOk && condCheck.ok && !!series[0];
  const rem = state.rem || {};
  const remWant = useRef(null);
  useEffect(() => {
    if (!wantRem) return undefined;
    remWant.current = remKey;
    if (rem.key === remKey && (rem.data || rem.error)) return undefined;
    const id = setTimeout(() => {
      const put = (v) => remWant.current === remKey && setState((st) => ({ ...st, rem: v }));
      lifeAt(lifePath, {
        remaining: { age: cond, bound: remBound }, confidence: ciLevel / 100,
        ...(condCov ? { covariates: condCov } : {}),
      })
        .then((res) => put({ key: remKey, data: res, error: null }))
        .catch((err) => put({ key: remKey, data: null, error: err.message }));
    }, 300);
    return () => clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wantRem, remKey, lifePath]);
  const remNow = wantRem && rem.key === remKey ? rem : null;

  const baseLabel = FUNCTIONS[active]?.axis || fnLabel(active, meta);
  const activeLabel = cond > 0 ? `${baseLabel} | survived to ${sLabel}` : baseLabel;
  const tAxisLabel =
    cond > 0 ? `additional time${unit ? ` (${unitInText(unit)})` : ""}` : tLabel;
  const multi = series.length > 1;

  // Per-series debounced re-evaluation against the backend (over the current
  // x-range when limits are set).
  const timers = useRef({});
  const seriesRef = useRef(series);
  seriesRef.current = series;
  // The series is pending from the keystroke until the curve for exactly
  // these values (and range) is back: nothing is read off the curve it holds
  // meanwhile, and an answer for values since changed is dropped (calcSeries.js).
  const runEval = (id, values, newValues) => {
    const key = requestKey(values, evalRange);
    setSeries((prev) => markPending(prev, id, key, newValues));
    clearTimeout(timers.current[id]);
    timers.current[id] = setTimeout(async () => {
      try {
        const res = await evaluateAt(evaluatePath, values || {}, evalRange);
        setSeries((prev) => applyAnswer(prev, id, key, { curves: res.curves }));
      } catch (err) {
        setSeries((prev) => applyAnswer(prev, id, key, { error: err.message }));
      }
    }, 300);
  };

  // When the x-limits change, recompute every series over the new range.
  // Skips the initial mount (the payload curves already span the default grid).
  const rangeReady = useRef(false);
  useEffect(() => {
    if (!evaluatePath) return; // params-only models can't be re-evaluated
    if (!rangeReady.current) {
      rangeReady.current = true;
      // Opened again on an age asked before: the stored curves run past the chart's end.
      if (!near || !(seriesRef.current[0]?.curves?.x?.at(-1) > nearHi * 1.01)) return;
    }
    seriesRef.current.forEach((s) => runEval(s.id, s.values));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [xLoNum, effHi, evaluatePath]);

  // A first combination that starts away from the stored curves (a category at
  // its base level): work its curves out once.
  useEffect(() => {
    const s0 = seriesRef.current[0];
    if (evaluatePath && s0?.stale && !s0.pending && !s0.error) runEval(s0.id, s0.values);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [evaluatePath]);

  const updateValue = (id, name, value) => {
    const current = series.find((s) => s.id === id);
    const updated = { ...current.values, [name]: value };
    runEval(id, updated, updated);
  };

  const addSeries = () => {
    if (series.length >= MAX_SERIES) return;
    const id = nextIdRef.current++;
    const values = nextCombinationValues(series, covariates, defaults());
    setSeries((prev) => [...prev, { id, values, curves: null, error: null }]);
    runEval(id, values);  // pending until its curve arrives
  };

  const removeSeries = (id) =>
    setSeries((prev) => prev.filter((s) => s.id !== id));

  const labelOf = (s) =>
    s.values
      ? covariates.map((c) => `${c.name}=${s.values[c.name]}${c.unit ? ` ${c.unit}` : ""}`).join(", ")
      : "Model";

  // Per-series curves, conditioned on the survived age when set.
  const views = series.map((s) => view(s.curves));

  // The time at the target reliability for each series, and (one series with
  // a life path) the model's exact value with its bound(s).
  const tarPoint = timeMode && lifePath && tar.key === tarKey ? tar.data?.points?.[0] : null;
  // Read off a curve only when it is the curve for the values on screen.
  const current = series.map(curveIsCurrent);
  // Function ``fn`` of series ``i`` at the time typed: the model's value, or "working", or
  // (only where the model can't be asked) the drawn curve's, marked approximate.
  const answerOf = (i, fn) => answerFor(exact[series[i]?.id], exactKeyOf(series[i]), fn, {
    canAsk: canAsk && !!askTimes,
    gridValue: () => (current[i] && tNum != null ? interp(views[i]?.x, views[i]?.[fn], tNum) : null),
  });
  const shownValue = (a, fn) => (a.value == null ? "—" : `${a.state === "approx" ? "≈ " : ""}${fmtFn(fn, a.value, unit)}`);
  const answer0 = !timeMode && series[0] ? answerOf(0, active) : null;
  // Each series' time: the model's own (from the life path), or "working" while it is on its
  // way; the drawn curve's crossing only where the model can't be asked (marked "≈"). Never
  // the curve while the model's answer is pending: a Bayesian model's curve is the posterior
  // predictive, whose B10 is not the B10 the model gives.
  const canAskTime = timeMode && !!lifePath && rValid && ciOk;
  const tarAnswers = series.map((s, i) => {
    const curveTime = rValid && current[i] ? timeAtValue(views[i]?.x, views[i]?.sf, rNum / 100) : null;
    if (!multi) return i === 0 ? timeAnswerFor(tar, tarKey, curveTime, { canAsk: canAskTime }) : null;
    return timeAnswerFor(tars[s.id], tarKeyOf(s), curveTime, { canAsk: canAskTime && hasCov });
  });
  const tarTimes = tarAnswers.map((a) => a?.value ?? null);
  const tarApprox = tarAnswers.map((a) => a?.state === "approx");
  // The answer is on its way: say so, rather than show the one before.
  const working = timeMode ? tarTimes[0] == null && rValid && (!!series[0]?.pending || tarAnswers[0]?.state === "working")
    : answer0?.state === "working";
  const WORKING = "Calculating…";

  // Backend flags impossible reliability (sf > 1 from a negative cumulative
  // hazard — additive-hazards models). Surface it rather than hide it.
  const curveWarning = series.map((s) => s.curves?.warning).find(Boolean);

  // The answer before the first failure or past the oldest age in the data
  // (dataRange from the fit): said with the shared extrapolation note. A time
  // found counts with its bound; a time typed counts as the age reached.
  const timeWords = (() => {
    if (!dataRange) return null;
    let lo = null;
    let hi = null;
    if (timeMode) {
      const ts = tarTimes.filter(Number.isFinite);
      if (!multi && tarPoint && ci.bound !== "none") {
        if (Number.isFinite(tarPoint.lower)) ts.push(tarPoint.lower);
        if (Number.isFinite(tarPoint.upper)) ts.push(tarPoint.upper);
      }
      if (!ts.length) return null;
      lo = Math.min(...ts);
      hi = Math.max(...ts);
    } else {
      if (tNum == null) return null;
      lo = hi = tNum + (cond > 0 ? cond : 0);
    }
    return timeExtrapolation(dataRange, lo, hi, unit ? unitInText(unit) : "", { prior: credible });
  })();
  // A covariate typed past the data's range is the bigger extrapolation often (ANA-DEG-04): said too.
  const covWords = hasCov ? covariateExtrapolation(covariates, series.map((s) => s.values)) : null;
  const extrapolation = [timeWords, covWords].filter(Boolean).join(" ") || null;
  // The covariate values the answer used, labelled beside it (ANA-CVR-14); one combination only.
  const inputsText = hasCov && !multi ? covariateInputsText(covariates, series[0]?.values) : "";
  const inputsLine = inputsText ? <span className="calc-answer-inputs text-muted sm">At {inputsText}</span> : null;

  // Confidence band of each series for the active function (raw scale only —
  // it isn't conditionalised, so it's hidden when a survived-age is set).
  // A library model (NRC/INL): no fit to bound, but its rate's spread across plants gives a band
  // (exp(-λ95 t) to exp(-λ5 t) on reliability), worked out here from the rate's 5% and 95%.
  const spreadBand = spread && !confidencePath && cond === 0 ? spreadCurves(spread, active, x) : null;
  const bandOf = (s) => {
    if (spreadBand) return s === series[0] ? spreadBand : null;
    const b = bands[s.id]?.data;
    // No band while the level typed isn't usable: the sentence must not say
    // "we're NaN% sure" or "150% sure" about bounds worked out at another level.
    return ci.bound !== "none" && ciOk && b && b.on === active && cond === 0 ? b : null;
  };

  // Chart: the active function for every series, plus a marker at t. The hover reads like the
  // answer above it: the time with its unit, the value as the read-out gives it (a probability in
  // %, a rate per unit), never Plotly's raw "(1932.36, 0.4107905)".
  const hoverUnit = unit ? ` ${unitInText(unit)}` : "";
  const hoverOf = (xs, ys, name) => ({
    text: (xs || []).map((xv, j) => (xv == null || ys?.[j] == null ? ""
      : `${formatNumber(xv)}${hoverUnit} · ${fmtFn(active, ys[j], unit)}`)),
    hovertemplate: `%{text}<extra>${name || ""}</extra>`,
  });
  const traces = [];
  (spreadBand ? series.slice(0, 1) : banded).forEach((s, i) => {
    const b = bandOf(s);
    if (!b) return;
    // Two-sided: a shaded band under the fitted line (added next). One-sided:
    // the bound alone, dashed. Several combinations: each in its own colour,
    // named only in the hover-free legend of one.
    const color = COLORS[i % COLORS.length];
    const bandName = multi ? undefined : b.spread ? SPREAD_LABEL
      : b.bound === "two-sided" ? `${ciLevel}% ${credible ? "credible" : "confidence"} band` : `${ciLevel}% ${b.bound} bound`;
    if (b.lower && b.upper) {
      traces.push(...bandPair(b.x, b.lower, b.upper, {
        name: bandName, connectgaps: false, ...(multi ? { fillcolor: tint(color), showlegend: false } : {}),
      }));
    } else {
      traces.push({
        x: b.x, y: b.lower || b.upper, mode: "lines", type: "scatter",
        line: { color, width: 1.5, dash: "dash" },
        name: bandName, showlegend: !multi, connectgaps: false, hoverinfo: "skip",
      });
    }
  });
  series.forEach((s, i) => {
    const cv = views[i];
    if (!cv) return;
    const color = COLORS[i % COLORS.length];
    traces.push({
      x: cv.x,
      y: cv[active],
      mode: "lines",
      line: { color, width: 2 },
      name: multi ? labelOf(s) : baseLabel,
      type: "scatter",
      connectgaps: false,
      ...hoverOf(cv.x, cv[active], multi ? labelOf(s) : baseLabel),
    });
    if (timeMode) {
      if (tarTimes[i] != null) {
        traces.push({ ...pointMarker(color), x: [tarTimes[i]], y: [rNum / 100], ...hoverOf([tarTimes[i]], [rNum / 100], "") });
      }
      return;
    }
    const y = answerOf(i, active).value;
    if (y != null && tNum != null) {
      traces.push({ ...pointMarker(color), x: [tNum], y: [y], ...hoverOf([tNum], [y], "") });
    }
  });

  // One curve alone needs no legend: the axis names it. With a band or a bound (a
  // dashed line nothing on screen named), or several curves (covariate combinations),
  // one goes inside the plot, in the corner the curves leave empty — top right where
  // they fall (reliability, density), top left where they rise.
  const showLegend = multi || traces.some((tr) => tr.name && tr.name !== baseLabel);
  const falling = active === "sf" || active === "df";

  // Plot axis range: a single manual bound falls back to the data extent for
  // the other end.
  const xRange = manualX ? [xLoNum != null ? xLoNum : 0, xHiNum != null ? xHiNum : xMaxView] : undefined;

  const layout = {
    height: 440,
    showlegend: showLegend,
    margin: { t: 8, r: 12 },
    legend: {
      orientation: "v",
      x: falling ? 0.985 : 0.015,
      xanchor: falling ? "right" : "left",
      y: 0.985,
      yanchor: "top",
      bgcolor: legendBg(),
    },
    xaxis: {
      title: { text: tAxisLabel },
      ...(manualX ? { range: xRange, autorange: false } : {}),
    },
    yaxis: { title: { text: activeLabel }, ...(active === "sf" || active === "ff" ? { tickformat: "~%" } : {}) },
    shapes: timeMode
      ? [
          ...(rValid ? [referenceShape({ y: rNum / 100, line: { dash: "dot" } })] : []),
          ...(tarTimes[0] != null ? [referenceShape({ x: tarTimes[0], line: { dash: "dot" } })] : []),
        ]
      : remainMode ? (remNow?.data?.value != null ? [referenceShape({ x: remNow.data.value, line: { dash: "dot" } })] : [])
      : tNum != null ? [referenceShape({ x: tNum, line: { dash: "dot" } })] : [],
  };
  // "CSV" beside the chart's PNG and SVG: the curve drawn, every function at
  // full precision, with the bound on the function shown (modelCsv.js).
  const csvBand = (s) => {
    const b = bandOf(s);
    return b && !b.spread ? { fn: active, level: ciLevel, credible, x: b.x, lower: b.lower, upper: b.upper } : null;
  };
  const curveCsv = {
    filename: csvFileName(name || "Model", "curve"),
    rows: () => curveCsvRows({
      series: series.map((s, i) => ({ label: labelOf(s), curve: views[i], band: csvBand(s) })).filter((s) => s.curve),
      unit, given: Number.isFinite(cond) ? cond : 0,
    }),
  };
  const unitWord = unit ? ` ${unitInText(unit)}` : "";
  const fmtTime = (v) => `${formatNumber(v)}${unitWord}`;

  return (
    <div className="calc">
      <div className="calc-body">
        <div className="calc-main">
      {/* The answer, read off the chart; every input sits in the card on the right. */}
      {timeMode ? (
        <Card size="inner" pad="sm" className="calc-answer">
          <span>
            Time when reliability falls to <b>{rValid ? `${formatDecimals(rNum, { max: 6 })}%` : "—"}</b>
            {rValid && Number.isInteger(Math.round((100 - rNum) * 1e6) / 1e6) ? ` (the B${100 - rNum} life)` : ""}
            {multi ? "" : ":"}
          </span>
          {!multi && (
            <span className="calc-answer-value">
              <b aria-live="polite">{tarTimes[0] != null ? `${tarApprox[0] ? "≈ " : ""}${fmtTime(tarTimes[0])}`
                : tarPoint?.between ? `between ${formatNumber(tarPoint.between[0])} and ${fmtTime(tarPoint.between[1])}`
                : working ? WORKING : "—"}</b>
              {spread && !confidencePath && rValid && (() => {
                const r = spreadTime(spread, rNum / 100);
                return r ? <span className="calc-answer-ci text-muted"> — {spreadRangeText(r.lower, r.upper, fmtTime)}</span> : null;
              })()}
              {ci.bound !== "none" && tarPoint && (() => {
                const words = boundWords(ciLevel, tar.data.bound, tarPoint.lower, tarPoint.upper, fmtTime, "", credible);
                return words ? <span className="calc-answer-ci text-muted"> — {words}</span> : null;
              })()}
            </span>
          )}
          {inputsLine}
        </Card>
      ) : remainMode ? (
        <Card size="inner" pad="sm" className="calc-answer">
          <span>Mean remaining life of a unit that has survived <b>{timeInWords(cond, unit)}</b>:</span>
          <span className="calc-answer-value">
            <b aria-live="polite">{!lifePath ? "—" : remNow?.data ? fmtTime(remNow.data.value)
              : remNow?.error ? "—" : WORKING}</b>
            {ci.bound !== "none" && remNow?.data && (() => {
              const d = remNow.data;
              const words = boundWords(ciLevel, d.bound, d.lower, d.upper, fmtTime, "", credible);
              return words ? <span className="calc-answer-ci text-muted"> — {words}</span> : null;
            })()}
          </span>
          {inputsLine}
        </Card>
      ) : (
      <Card size="inner" pad="sm" className="calc-answer">
        <span>
          {fnLabel(active, meta)} {cond > 0 ? "for a further" : "at"}{" "}
          <b>{timeInWords(tCheck.ok ? tCheck.value : null, unit)}</b>
          {cond > 0 ? `, having survived ${sLabel}` : ""}{multi ? "" : ":"}
          {ageWindow && <span className="calc-answer-window text-muted"> (ages {ageWindow})</span>}
        </span>
        {!multi && (
          <span className="calc-answer-value">
            <b aria-live="polite">{working ? WORKING
              : tCheck.ok && answer0 ? shownValue(answer0, active) : "—"}</b>
            {tCheck.ok && !working && answer0?.value != null && (() => {
              // The bound as a label (#292): "at least 38% (90% one-sided)", at exactly the time typed.
              if (spreadBand) {
                const sp = spreadCurves(spread, active, [tNum]);
                const lo = sp?.lower?.[0];
                const hi = sp?.upper?.[0];
                return lo != null && hi != null
                  ? <span className="calc-answer-ci text-muted"> — {spreadRangeText(lo, hi, (v) => fmtFn(active, v, unit))}</span> : null;
              }
              if (cond > 0 && condPoint) {
                const words = boundWords(ciLevel, bound, condPoint.lower, condPoint.upper, (v) => fmtFn(active, v, unit), "", credible);
                return words ? <span className="calc-answer-ci text-muted"> — {words}</span> : null;
              }
              const pb = wantPtBand && ptBand.key === ptBandKey ? ptBand.data : null;
              if (!pb) return null;
              const words = boundWords(ciLevel, pb.bound, pb.lower, pb.upper, (v) => fmtFn(active, v, unit), "", credible);
              return words ? <span className="calc-answer-ci text-muted"> — {words}</span> : null;
            })()}
          </span>
        )}
        {inputsLine}
      </Card>
      )}
      {spread && <p className="text-muted calc-spread-words">{spreadWords(spread)}</p>}
      {timeMode && lifePath && tar.key === tarKey && tar.error && (
        <p className="text-muted" style={{ margin: "0 0 0.4rem" }}>Couldn't compute the time: {tar.error}</p>
      )}
      {/* No confidence path (made from parameters): the note beside the inputs says why already. */}
      {timeMode && confidencePath && tarPoint && tar.data?.bounds_note && ci.bound !== "none" && (
        <p className="text-muted" style={{ margin: "0 0 0.4rem" }}>{tar.data.bounds_note}</p>
      )}
      {timeMode && tarPoint?.note && (
        <p className="text-muted mt-0 mb-0-5">{tarPoint.note}</p>
      )}
      {timeMode && tarPoint?.lower_note && ci.bound !== "none" && (
        <p className="text-muted" style={{ margin: "0 0 0.4rem" }}>{tarPoint.lower_note}</p>
      )}
      {curveWarning && <Callout tone="warning">{curveWarning}</Callout>}
      <ExtrapolationNote words={extrapolation} />
      {confidencePath && ci.bound !== "none" && bandError && (
        <p className="text-muted" style={{ margin: "0 0 0.4rem" }}>
          Couldn't compute {credible ? "credible intervals" : "confidence bounds"}: {bandError}
        </p>
      )}
      {confidencePath && ci.bound !== "none" && bandNote && !timeMode && (
        <p className="text-muted mt-0 mb-1">{bandNote}</p>
      )}
      {remainMode && (
        <p className="text-muted" style={{ margin: "0 0 0.4rem" }}>
          {!lifePath ? "This model can't give a mean remaining life."
            : remNow?.error ? remNow.error
            : "The average further time a unit that age lasts, from the fitted model. The chart shows its reliability from that age on."}
          {ci.bound !== "none" && remNow?.data?.bounds_note ? ` ${remNow.data.bounds_note}` : ""}
        </p>
      )}
      {!timeMode && !remainMode && cond > 0 && ci.bound !== "none" && (() => {
        // Given a survived age: say why there's no bound, where there's none.
        const why = active === "df"
          ? "No bound on the density given a survived age: choose reliability, chance of failing, hazard or cumulative hazard for one."
          : wantCond && condBand.key === condKey && condBand.error ? `No bound: ${condBand.error}`
          : condData?.bounds_note !== functions.bands_note ? condData?.bounds_note || null : null; // said beside the inputs
        return why ? <p className="text-muted" style={{ margin: "0 0 0.4rem" }}>{why}</p> : null;
      })()}

      {multi && timeMode ? (
        <table className="table table-numbers">
          <thead>
            <tr>
              <th>Combination</th><th>Time at R = {rValid ? `${rNum}%` : "—"}{unitWord ? ` (${unitWord.trim()})` : ""}</th>
              {lifePath && ci.bound !== "none" && <th>{ciLevel}% {tarBound === "two-sided" ? "range" : `${tarBound} bound`}</th>}
            </tr>
          </thead>
          <tbody>
            {series.map((s, i) => {
              const pt = tarOf(s);
              return (
                <tr key={s.id}>
                  <td><Swatch color={COLORS[i % COLORS.length]}>{labelOf(s)}</Swatch></td>
                  <td>{tarTimes[i] != null ? `${tarApprox[i] ? "≈ " : ""}${formatNumber(tarTimes[i])}`
                    : s.pending || tarAnswers[i]?.state === "working" ? WORKING : "—"}</td>
                  {lifePath && ci.bound !== "none" && (
                    <td>
                      {pt ? (tarBound === "two-sided"
                        ? formatRange(pt.lower, pt.upper)
                        : tarBound === "lower" ? (pt.lower != null ? `≥ ${formatNumber(pt.lower)}` : "—")
                          : (pt.upper != null ? `≤ ${formatNumber(pt.upper)}` : "—"))
                        : tars[s.id]?.error ? "—" : "…"}
                    </td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : multi ? (
        // Several functions side by side: scrolls inside itself on a phone.
        <ScrollCue className="calc-multi-scroll">
        <table className="table table-numbers">
          <thead>
            <tr>
              <th>
                {ageWindow ? `ages ${ageWindow}` : `at t = ${tNum != null ? formatNumber(tNum, { sig: 6 }) : "—"}`}
              </th>
              {meta.map((m) => (
                <th key={m.id} title={m.label}>
                  {fnLabel(m.id, meta)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {series.map((s, i) => (
              <tr key={s.id}>
                <td><Swatch color={COLORS[i % COLORS.length]}>{labelOf(s)}</Swatch></td>
                {meta.map((m) => (
                  <td key={m.id}>
                    {(() => {
                      const a = answerOf(i, m.id);
                      if (a.state === "working") return "…";
                      return a.value == null ? "—" : `${a.state === "approx" ? "≈ " : ""}${fmtFn(m.id, a.value)}`;
                    })()}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        </ScrollCue>
      ) : null}

      {hasCov && (
        <CovariateRow
          series={series}
          covariates={covariates}
          onUpdate={updateValue}
          onAdd={addSeries}
          canAdd={series.length < MAX_SERIES}
          onEdit={() => setCovModal(true)}
          labelOf={labelOf}
          note={series.length === 1 ? startNote(covariates, series[0]?.values, bases) : null}
        />
      )}
      {byAge ? (
        <CalcAgeChart path={evaluatePath} series={series} nameOf={(s) => (multi ? labelOf(s) : baseLabel)} fn={active} further={tNum} age={cond}
                      now={series.map((_, i) => answerOf(i, active).value)} words={timeInWords(tNum, unit)} unit={unit}
                      fmt={(v) => fmtFn(active, v, unit)} name={name} fill={fill} />
      ) : <Plot data={traces} layout={layout} download={`${name || "Model"} — ${activeLabel}`} fill={fill} csv={curveCsv} />}
        </div>

        <div className="calc-side-rail">
            <Panel mode="inline" compact className="calc-rail-panel" title="Inputs">
              <div className="calc-eval-body">
                <SegmentedControl
                  label="What to calculate"
                  size="sm"
                  stack
                  className="calc-mode"
                  value={mode}
                  onChange={setMode}
                  options={[
                    { value: "value", label: "At a time" },
                    { value: "time", label: "Time at reliability", title: "The time by which reliability falls to a level: R = 90% is the B10 life" },
                    { value: "remaining", label: "Remaining life", title: "The mean remaining life of a unit that has survived to an age" },
                  ]}
                />
                {timeMode ? (
                  <>
                  <PercentField size="compact" label="Reliability" value={String(rTarget ?? "")} onChange={setRTarget}
                    check={pcts.checks.reliability} />
                  <div className="chip-row calc-blives" role="group" aria-label="B-lives">
                    {B_LIVES.map(([r, b]) => (
                      <Chip key={b} tone={rNum === r ? "accent" : "neutral"} onClick={() => setRTarget(r)}
                            aria-pressed={rNum === r} title={`Reliability ${r}%: the ${b} life`}>
                        {b}
                      </Chip>
                    ))}
                  </div>
                  </>
                ) : remainMode ? (
                <Field size="compact" label="Age now"
                       error={!condCheck.ok ? condCheck.message : null}
                       help={condCheck.note || "How long the unit has run without failing."}>
                  <QuantityInput
                    type="text" inputMode="decimal" autoComplete="off" spellCheck={false} chars={8}
                    suffix={unit ? unitInText(unit) : null}
                    value={condInput}
                    placeholder="0"
                    onChange={setCondAge}
                  />
                </Field>
                ) : (
                <>
                <Field size="compact" label="Function">
                  <Select
                    value={active}
                    onChange={setActive}
                    className="calc-fn"
                    options={meta.map((m) => ({ value: m.id, label: fnLabel(m.id, meta) }))}
                  />
                </Field>
                <Field size="compact" label="Age now"
                       error={!condCheck.ok ? condCheck.message : null}
                       help={condCheck.note || "How long it has run without failing, in service or in burn-in before it ships. Blank for a new unit."}>
                  <QuantityInput
                    type="text" inputMode="decimal" autoComplete="off" spellCheck={false} chars={13}
                    suffix={unit ? unitInText(unit) : null}
                    value={condAge}
                    placeholder="0 (a new unit)"
                    onChange={setCondAge}
                  />
                </Field>
                <Field size="compact" label={cond > 0 ? "Further time" : "At age"}
                       error={!tCheck.ok ? tCheck.message : null}
                       help={(() => {
                         // The ages it covers from the age now, where it started (until
                         // changed), and that a unit may be typed.
                         const words = [
                           ageWindow ? `Time past the age now: ages ${ageWindow}.` : null,
                           tCheck.note || null,
                           !tCheck.note && state.tFrom && STARTING_WORDS[state.tFrom] && String(t) === String(state.tStart)
                             ? STARTING_WORDS[credible && state.tFrom === "b10" ? "average" : state.tFrom] : null,
                           tCheck.ok && !cond && sourceWords ? sourceWords(tCheck.value) : null,
                           !tCheck.note && calendarUnit(unit) ? "A unit works too, e.g. 6 months or 1 year." : null,
                         ].filter(Boolean);
                         return words.length ? words.join(" ") : null;
                       })()}>
                  {/* Text, not a number box: a time may carry its unit ("1 year"). */}
                  <QuantityInput
                    type="text" inputMode="decimal" autoComplete="off" spellCheck={false} chars={8}
                    suffix={unit ? unitInText(unit) : null}
                    value={t}
                    onChange={setT}
                  />
                </Field>
                {canByAge && (
                  <SegmentedControl label="Chart over" showLabel size="sm" value={byAge ? "age" : "time"}
                                    onChange={(v) => setState((st) => ({ ...st, over: v }))}
                                    options={[{ value: "time", label: "Further time" },
                                      { value: "age", label: "Age now", title: "The same further time from each age: how much a burn-in, or the age it has, changes the answer" }]} />
                )}
                </>
                )}
                {/* Given a survived age the density has no bound, so its controls step aside. */}
                {confidencePath && !(cond > 0 && active === "df" && !remainMode) && (
                  <>
                    <Field size="compact" label={credible ? "Credible bound" : "Confidence bound"}>
                      <Select
                        value={ci.bound}
                        onChange={(v) => setCi({ bound: v })}
                        options={boundOptions(timeMode || remainMode ? "time" : active)}
                      />
                    </Field>
                    {ci.bound !== "none" && (
                      <PercentField size="compact" label={credible ? "Credible level" : "Confidence level"} value={String(ci.level ?? "")}
                        onChange={(v) => setCi({ level: v })} check={pcts.checks.level} />
                    )}
                  </>
                )}
                {/* A Bayesian update's bounds are credible intervals: say so beside the level. */}
                {spread && !confidencePath && (
                  <p className="calc-note text-muted xs">Shaded: {SPREAD_LABEL.toLowerCase()}, not a confidence band.</p>
                )}
                {(!confidencePath || credible) && functions.bands_note && (
                  <p className="calc-note text-muted xs">{functions.bands_note}</p>
                )}
                {!byAge && <div className="cluster">
                  <button type="button" className="secondary calc-axis-btn" onClick={() => setAxisOpen(true)}
                          aria-haspopup="dialog">
                    Axes
                  </button>
                  <span className="calc-axis-now text-muted sm">{axisWords}</span>
                  {nearHi != null && (
                    <Button variant="link" size="sm" onClick={() => setState((st) => ({ ...st, wholeCurve: near }))}>
                      {near ? "Whole curve" : "Around the age asked"}
                    </Button>
                  )}
                </div>}
              </div>
            </Panel>
            {params && params.length > 0 && (
              <Panel mode="inline" compact className="calc-rail-panel calc-params-panel" title="Parameters"
                     aside={<CsvButton what="the parameters" filename={csvFileName(name || "Model", "parameters")}
                                       rows={() => paramsCsvRows({
                                         params: params.map((p) => ({ ...p, label: labelOfParam(p) })),
                                         ciLabel: ciLabel || "90%",
                                       })} />}
                     facts={[...params.map((p) => ({
                       key: p.name,
                       label: labelOfParam(p),
                       value: formatNumber(p.value, { sig: 4 }),
                       bound: p.ci ? paramBound(formatNumber(p.ci[0]), formatNumber(p.ci[1]), ciLabel) : null,
                     })), ...extras.map((p) => ({ key: p.name, ...extraParamView(p.name, p.value, unit, (v) => formatNumber(v, { sig: 4 })) })),
                     ...rates.map((q) => ({ key: q.key, label: q.label, value: q.value, bound: q.ci && paramBound(q.lower, q.upper, ciLabel) }))]}>
                {ciNote ? <p className="param-ci-note text-muted xs">{ciNote}</p> : <CiNote params={params} level={ciLabel} exact={exactRate} />}
              </Panel>
            )}
            {/* A saved single-distribution model: its stress-strength interference with another. */}
            {stressStrengthId && <StressStrength modelId={stressStrengthId} unit={unit} distribution={distribution}
                                                  params={stressStrengthParams} />}
          </div>
      </div>

      {axisOpen && (
        <AxesDialog unit={unit} xMin={xMin} xMax={xMax} onXMin={setXMin} onXMax={setXMax} manual={manualX}
                    reworked={!!evaluatePath} onClose={() => setAxisOpen(false)} />
      )}
      {hasCov && covModal && (
        <CombosDialog onClose={() => setCovModal(false)}>
          <CovariateCombos
            series={series}
            covariates={covariates}
            onUpdate={updateValue}
            onRemove={removeSeries}
            onAdd={addSeries}
            canAdd={series.length < MAX_SERIES}
          />
        </CombosDialog>
      )}
    </div>
  );
}

// Axes: where the chart starts and ends. Not a form: it changes the chart as it's typed, so it has
// no Cancel or Save, only Reset to auto (when set) and Done.
function AxesDialog({ unit, xMin, xMax, onXMin, onXMax, manual, reworked, onClose }) {
  return (
    <Modal
      title="Axes"
      className="modal-sm calc-axis-modal"
      onClose={onClose}
      footer={(
        <>
          {manual && <Button variant="secondary" onClick={() => { onXMin(""); onXMax(""); }}>Reset to auto</Button>}
          <Button onClick={onClose}>Done</Button>
        </>
      )}
    >
      <fieldset className="calc-axis-group">
        <legend>Time axis</legend>
        <p className="text-muted">
          Where the chart starts and ends. Leave a box blank and it fits the model's curves.
          {reworked ? " The curves are worked out again over the range you set." : ""}
          {" "}It changes as you type.
        </p>
        <div className="calc-axis-body">
          <Field label="From">
            <QuantityInput placeholder="auto" suffix={unit ? unitInText(unit) : null} chars={8}
                           value={xMin} onChange={onXMin} />
          </Field>
          <Field label="To">
            <QuantityInput placeholder="auto" suffix={unit ? unitInText(unit) : null} chars={8}
                           value={xMax} onChange={onXMax} />
          </Field>
        </div>
      </fieldset>
    </Modal>
  );
}

// The covariate combinations overlaid on the chart: each change applies as it's made, so Done closes it.
function CombosDialog({ onClose, children }) {
  return (
    <Modal title="Covariate combinations" onClose={onClose} footer={<Button onClick={onClose}>Done</Button>}>
      <p className="text-muted mt-0">
        Each combination is evaluated by the model and overlaid on the chart.
        Changes apply live.
      </p>
      <div className="calc-cov-modal">{children}</div>
    </Modal>
  );
}
