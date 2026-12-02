import { useEffect, useState } from "react";
import Select from "./Select.jsx";
import RegressionLife from "./RegressionLife.jsx";
import { useTvcEvaluation } from "./TvcResult.jsx";
import { AUTO_BOUND } from "../levels.js";
import { lifeAt } from "../api.js";
import { formatBound, formatNumber, formatRange, roundSig } from "../format.js";
import { boundWords, timeAtValue } from "../lifeResults.js";
import { boundUnavailable, meanLevels, meanLifeAnswer, medianOf } from "../meanLife.js";
import { unitInText } from "./unitText.js";
import { paramView } from "./LifeSummary.jsx";
import { SHARED_SHAPE_NOTE, intervalLevel, sharesShape } from "../modelFrame.js";
import { withUnit as covariateWithUnit } from "./stressName.js";
import FriendlyUnitSwitch, { useFriendlyUnit } from "./FriendlyUnit.jsx";
import { friendlyText } from "../friendlyTime.js";
import { SPREAD_LABEL, rateSpread, spreadMean, spreadTime, spreadWords } from "../rateSpread.js";
import CsvButton from "./CsvButton.jsx";
import { csvFileName } from "../csv.js";
import { bLivesCsvRows, paramsCsvRows } from "../modelCsv.js";
import Panel from "./Panel.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import "./ModelCharacteristics.css";

// The Model characteristics tab's mean life: the MTTF with its one-sided
// lower bound at the page's confidence (shared with the calculator), and for
// a non-parametric estimate the mean counted to a horizon the viewer can set.
// The fit carries its life at 90%; another level or horizon is fetched from
// the model's life path and kept here, so going back to it doesn't ask again.
const cache = new Map();

// What the mean is beside the median, and which way round they are here:
// a long right tail puts the mean later; a mixture's early group, or a
// left-skewed curve, can put it earlier.
export function meanVsMedian(noun, answer, median) {
  const lead = `The average ${noun} to failure. It isn't the median (B50, when half have failed)`;
  const mean = Number(answer?.value);
  const med = Number(median);
  if (!Number.isFinite(mean) || !Number.isFinite(med) || median == null) return `${lead}.`;
  if (mean > med * 1.005) return `${lead}: a few long-lived units pull the mean up, so here it's the later of the two.`;
  if (mean < med * 0.995) return `${lead}: a group of early failures pulls the mean down, so here it's the earlier of the two.`;
  return `${lead}, though here the two are about the same.`;
}

function useMeanLife(result, level, tau) {
  const path = result.functions?.life_path;
  const stored = result.life || null;
  const storedFits = stored && Math.abs(stored.confidence * 100 - level) < 1e-6 && tau == null;
  const key = path ? `${path}|${level}|${tau ?? ""}` : null;
  const [got, setGot] = useState(() => (key && cache.has(key) ? { key, data: cache.get(key) } : null));
  useEffect(() => {
    if (!key || storedFits || !(level > 0 && level < 100)) return undefined;
    if (cache.has(key)) {
      setGot({ key, data: cache.get(key) });
      return undefined;
    }
    let live = true;
    const id = setTimeout(() => {
      lifeAt(path, { confidence: level / 100, ...(tau != null ? { tau } : {}) })
        .then((data) => {
          cache.set(key, data);
          if (live) setGot({ key, data });
        })
        .catch((error) => live && setGot({ key, error }));
    }, 250);
    return () => {
      live = false;
      clearTimeout(id);
    };
  }, [key, storedFits, level, path, tau]);
  if (storedFits || !key) return { life: stored, level: stored ? stored.confidence * 100 : level, pending: false };
  const mine = got?.key === key ? got : null;
  if (mine?.data) return { life: mine.data, level, pending: false };
  // A request that failed (a shared page's viewer can't ask the model):
  // the saved figures at their own level, and why.
  if (mine?.error) return { life: stored, level: stored ? stored.confidence * 100 : level, pending: false, error: mine.error };
  return { life: stored, level, pending: true };
}

// The horizon of a non-parametric mean life (#85), typed in place: sent when
// it is a time above zero; the answer refetches after a pause.
function HorizonInput({ tau, unit, onChange }) {
  const show = (v) => (v != null ? String(roundSig(Number(v), 6)) : "");
  const [text, setText] = useState(show(tau));
  const [prev, setPrev] = useState(tau);
  if (tau !== prev) {
    setPrev(tau);
    if (Number(text) !== Number(tau)) setText(show(tau));
  }
  return (
    <Field size="compact" label="Count up to">
      <QuantityInput
        min="0" suffix={unit || null} chars={8}
        value={text}
        onChange={(t) => {
          setText(t);
          const v = Number(t);
          if (t !== "" && Number.isFinite(v) && v > 0) onChange(v);
        }}
      />
    </Field>
  );
}

// A one-sided lower bound in the Panel's form: "≥ 467 hours · 90% one-sided" (a Bayesian
// update's: "… one-sided credible").
const lowerBound = (lo, level, credible = false) => formatBound(null, { lower: lo }, { side: "lower", level, credible });

// The usual B-lives: the time by which 1%, 5%, 10% and half have failed.
const B_LABELS = [["B1", 0.01], ["B5", 0.05], ["B10", 0.1], ["B50", 0.5]];
const B_NAMES = { B50: "B50 (median)" };

// The B-lives card: each with its one-sided lower bound at the page's
// confidence, from the same life answer as the mean.
// ``friendly``: a calendar unit to show each B-life in as well (friendlyTime.js).
function BLivesCard({ life, level, pending, unit, noun = "time", credible = false, spread = null, friendly = null, name = "" }) {
  const u = unit ? ` ${unit}` : "";
  const also = (v) => friendlyText(v, unit, friendly);
  const rows = (life?.b_lives || []).filter((b) => B_LABELS.some(([l]) => l === b.label));
  // A library model: each B-life's range across plants, from the rate's 5% and 95% (no fit, no lower bound).
  const across = (b) => {
    const r = spreadTime(spread, 1 - b.p);
    return r ? `${formatNumber(r.lower)} – ${r.upper == null ? "no limit" : formatNumber(r.upper)}` : "";
  };
  return (
    <Panel mode="inline" compact className="model-chars-card" title="B-lives"
           aside={rows.length > 0 && (
             <CsvButton what="the B-lives" filename={csvFileName(name, "B-lives")}
                        rows={() => bLivesCsvRows({ rows, unit, level, credible, spread: spread ? (b) => spreadTime(spread, 1 - b.p) : null })} />
           )}
           facts={rows.map((b) => ({
             key: b.label,
             label: B_NAMES[b.label] || b.label,
             value: <>{b.value != null ? `${formatNumber(b.value)}${u}`
               : b.between ? `${formatNumber(b.between[0])}–${formatNumber(b.between[1])}${u}` : "—"}
               {b.value != null && also(b.value) && <span className="friendly-unit text-muted xs">{also(b.value)}</span>}</>,
             bound: spread ? (across(b) ? `${across(b)}${u} · ${SPREAD_LABEL}` : null)
               : b.lower != null ? lowerBound(`${formatNumber(b.lower)}${u}`, level, credible)
               : pending ? "…" : b.lower_note ? "no bound" : null,
             title: b.lower_note || `${b.label}: the ${noun} by which ${Math.round(b.p * 100)}% have failed`,
           }))}>
      {!rows.length && <p className="text-muted sm mf-pad">{pending ? "Working out the B-lives…" : "This model gives no B-lives."}</p>}
      {rows.some((b) => b.between) && (
        <p className="text-muted sm mf-pad">
          Inspection data: each B-life is the interval between the two inspections it falls in; the data can&apos;t
          say where within it.{rows.some((b) => b.lower_note) ? ` ${rows.find((b) => b.lower_note).lower_note}` : ""}
        </p>
      )}
      <p className="text-muted sm mf-pad">
        B10 is the {noun} by which 10% have failed (90% still running): the usual design life.
      </p>
    </Panel>
  );
}

// The Model characteristics tab: the model's key figures in one sheet. A
// fitted distribution, spline, estimate or discrete fit: the mean life and
// the B-lives at the page's confidence. A regression: the same at the
// calculator's covariates; covariates that change over time: along its
// schedule. ``level`` / ``onLevel``: the page's confidence (%), shared with
// the calculator. ``onBLives`` opens the calculator's Time at reliability;
// ``calc`` / ``tvc``: the calculator's state (its covariates, its schedule);
// ``onCalc`` opens the calculator.
export default function ModelCharacteristics(props) {
  const { result } = props;
  if (result.kind === "regression" && result.tvc) return <TvcCharacteristics {...props} />;
  if (result.kind === "regression") return <RegressionCharacteristics {...props} />;
  return <LifeCharacteristics {...props} />;
}

function LifeCharacteristics({ result, level, onLevel, onBLives = null, name = "" }) {
  const [tau, setTau] = useState(null);
  const lvl = Number(level) > 0 && Number(level) < 100 ? Number(level) : 90;
  const { life, level: shownLevel, pending, error } = useMeanLife(result, lvl, tau);
  const unit = result.unit ? unitInText(result.unit) : "";
  const withUnit = (v) => `${formatNumber(v)}${unit ? ` ${unit}` : ""}`;
  const answer = meanLifeAnswer(result, life?.mttf);
  const median = medianOf(life);
  // The answers also in a friendlier calendar unit ("9,730 days (≈ 26.6 years)").
  const friendly = useFriendlyUnit(result.unit, median ?? life?.mttf?.value);
  const also = (v) => {
    const t = friendlyText(v, result.unit, friendly);
    return t ? ` (${t})` : "";
  };
  const np = result.kind === "nonparametric";
  const canPick = !!result.functions?.life_path && !!onLevel;
  const horizon = np ? (tau ?? life?.mttf?.tau ?? null) : null;
  const unavailable = boundUnavailable(error, result.life?.confidence);
  // A Bayesian update's bounds are credible ones, and its parameters are shown here (it may have no plot tab).
  const lv = intervalLevel(result);
  const discrete = result.kind === "discrete";
  const noun = discrete ? "count" : "time";
  // A library model (NRC/INL): its rate's spread across plants, said in words first.
  const spread = rateSpread(result);
  const spreadLife = spreadMean(spread);

  // The rows of the mean-life section: [key, label, value, bound under it, a note in the card].
  let rows;
  if (!life) {
    rows = [["mean", "Mean life (MTTF)", pending ? "…" : "—", null, pending ? null : unavailable || "This model gives no mean life."]];
  } else if (answer.kind === "none") {
    rows = [["mean", "Mean life (MTTF)", "None", null, answer.why]];
  } else {
    const meanAlso = friendlyText(answer.value, result.unit, friendly);
    const lower = spreadLife
      ? (spreadLife.upper == null
        ? `≥ ${withUnit(spreadLife.lower)} · ${SPREAD_LABEL}`
        : `${formatRange(spreadLife.lower, spreadLife.upper)}${unit ? ` ${unit}` : ""} · ${SPREAD_LABEL}`)
      : answer.lower != null ? lowerBound(`${withUnit(answer.lower)}${also(answer.lower)}`, shownLevel, lv.credible) : pending ? "…" : null;
    rows = [[
      "mean",
      answer.kind === "restricted" ? `Mean to ${withUnit(answer.tau)}` : "Mean life (MTTF)",
      <>{withUnit(answer.value)}{meanAlso && <span className="friendly-unit text-muted xs">{meanAlso}</span>}</>,
      lower,
      null,
    ]];
  }
  const bound = answer.lower != null ? boundWords(shownLevel, "lower", answer.lower, null, withUnit) : "";

  return (
    <div className="detail-panel mf-l6 model-chars">
      {spread && (
        <Panel mode="inline" compact className="model-chars-card" title="Failure rate">
          <p className="mf-pad model-chars-spread">{spreadWords(spread)}</p>
          <p className="text-muted sm mf-pad">
            The ranges here are that spread from plant to plant, as the source gives it, not confidence or credible
            intervals from a fit: reliability at a time lies between e<sup>−λ95·t</sup> and e<sup>−λ5·t</sup>, the mean
            life between 1/λ95 and 1/λ5.
          </p>
        </Panel>
      )}
      <Panel mode="inline" compact className="model-chars-card" title="Mean life"
             aside={canPick && life && (
               <Select
                 value={lvl}
                 onChange={(v) => onLevel(Number(v))}
                 className="model-chars-conf"
                 ariaLabel="Confidence of the lower bound"
                 title="The confidence of the lower bound (one-sided), shared with the Calculator"
                 options={meanLevels(lvl).map((l) => ({ value: l, label: `${l}% lower bound` }))}
               />
             )}
             facts={rows.map(([key, label, value, sub]) => ({
               key, label, value, bound: sub,
               title: bound ? `${label}: ${withUnit(answer.value)}; ${bound}.` : undefined,
             }))}>
        {rows.map(([key, , , , note]) => note && <p className="text-muted sm mf-pad" key={`${key}-note`}>{note}</p>)}
        {np && life && horizon != null && (
          <div className="model-chars-input">
            <HorizonInput tau={horizon} unit={unit} onChange={setTau} />
          </div>
        )}
        {life && (
          <div className="model-chars-what text-muted sm">
            {answer.kind !== "none" && <p>
              {answer.kind === "restricted"
                ? "The average time to failure, counting only up to that time: some units were still running at the end of the data, so the full mean can't be estimated. Move the time to see how the mean grows."
                : meanVsMedian(noun, answer, median)}
              {median != null && answer.kind === "mean" && <> Here the median is <b>{withUnit(median)}{also(median)}</b>.</>}
            </p>}
            {answer.kind === "none" && median != null && (
              <p>The median (B50, when half have failed) is <b>{withUnit(median)}{also(median)}</b>: quote that instead.</p>
            )}
            {answer.caveat && <p className="text-muted">{answer.caveat}</p>}
            {unavailable && <p className="text-muted">{unavailable}</p>}
            {life.bounds_note && !spread && <p className="text-muted">{life.bounds_note}</p>}
          </div>
        )}
        {life && <FriendlyUnitSwitch unit={result.unit} value={friendly} className="model-chars-friendly" />}
        {onBLives && (
          <button type="button" className="link model-chars-blives" onClick={onBLives}>
            Another reliability: use Time at reliability in the Calculator ›
          </button>
        )}
      </Panel>
      <BLivesCard life={life} level={shownLevel} pending={pending} unit={unit} noun={noun} credible={lv.credible}
                  spread={spread} friendly={friendly} name={name} />
      {lv.credible && <CredibleParams result={result} label={lv.label} name={name} />}
    </div>
  );
}

// A Bayesian update's parameters (posterior medians) with their credible
// intervals, and why there's no probability plot when there isn't one.
function CredibleParams({ result, label, name = "" }) {
  const params = result.params || [];
  if (!params.length) return null;
  return (
    <Panel mode="inline" compact className="model-chars-card" title="Parameters" sub={`median, ${label} interval`}
           aside={<CsvButton what="the parameters" filename={csvFileName(name, "parameters")}
                             rows={() => paramsCsvRows({ params: params.map((p) => ({ ...p, label: paramView(result, p).label })), ciLabel: label })} />}
           facts={params.map((p) => {
             const v = paramView(result, p);
             return { key: p.name, label: v.label, value: v.value, bound: v.ci ? `${v.ci} · ${label}` : null };
           })}>
      {result.bayes?.label && <p className="text-muted sm mf-pad">{result.bayes.label}. {result.bayes.words}</p>}
      {result.plot_note && <p className="text-muted sm mf-pad">{result.plot_note}</p>}
    </Panel>
  );
}

// The confidence picker of the B-lives' lower bound, shared with the calculator.
function LevelSelect({ level, onLevel }) {
  if (!onLevel) return null;
  return (
    <Select
      value={level}
      onChange={(v) => onLevel(Number(v))}
      className="model-chars-conf"
      ariaLabel="Confidence of the lower bound"
      title="The confidence of the lower bound (one-sided), shared with the Calculator"
      options={meanLevels(level).map((l) => ({ value: l, label: `${l}% lower bound` }))}
    />
  );
}

// "temp_C 79.4, load 0.7": the covariate values the figures are at.
function atWords(fields, values) {
  return (fields || []).map((f) => `${covariateWithUnit(f.name, f.unit)} ${values?.[f.name] ?? "—"}`).join(", ");
}

// A regression's B-lives and mean at the calculator's first covariate
// combination: with lower bounds from its life path, or (Cox, frailty: no
// life path) read off its curve there, without bounds.
function RegressionCharacteristics({ result, level, onLevel, calc, onCalc }) {
  const fns = result.functions || {};
  const s0 = calc?.series?.[0];
  const lvl = Number(level) > 0 && Number(level) < 100 ? Number(level) : 90;
  const unit = result.unit ? unitInText(result.unit) : "";
  const at = atWords(fns.covariates, s0?.values);
  const curve = s0?.curves || fns.curves;
  const read = !fns.life_path && curve
    ? B_LABELS.map(([label, p]) => ({ label, p, value: timeAtValue(curve.x, curve.sf, 1 - p), lower: null }))
    : null;
  return (
    <div className="detail-panel mf-l6 model-chars">
      <Panel mode="inline" compact className="model-chars-card" title="At these covariates"
             aside={fns.life_path && <LevelSelect level={lvl} onLevel={onLevel} />}>
        <p className="text-muted sm mf-pad">
          A regression model's life depends on the covariates. These figures are at <b>{at || "the defaults"}</b>
          {calc?.series?.length > 1 ? " (the Calculator's first combination)" : ""}.
          {onCalc && <> <button type="button" className="link" onClick={onCalc}>Change them in the Calculator ›</button></>}
        </p>
        {sharesShape(result) && <p className="text-muted sm mf-pad">{SHARED_SHAPE_NOTE}</p>}
      </Panel>
      {fns.life_path ? (
        <div className="model-chars-card rl-wrap">
          <RegressionLife path={fns.life_path} note={fns.life_note} values={s0?.values} level={lvl} unit={result.unit} />
        </div>
      ) : (
        <>
          <BLivesCard life={{ b_lives: read || [] }} level={lvl} pending={false} unit={unit} />
          {fns.life_note && <p className="text-muted model-chars-note">{fns.life_note}</p>}
        </>
      )}
    </div>
  );
}

// Covariates that change over time: the B-lives and mean along the
// calculator's schedule.
function TvcCharacteristics({ result, tvc, onCalc }) {
  // Each B-life with its 90% one-sided lower bound, whatever bound the
  // Calculator shows (where the model has bounds along a schedule).
  const { res, error, body } = useTvcEvaluation(result, { ...(tvc || {}), bound: AUTO_BOUND, level: 90 }, {
    on: "sf", bound: "lower", reliability: B_LABELS.map(([, p]) => 1 - p),
  });
  const unit = result.unit ? unitInText(result.unit) : "";
  const curves = res?.curves;
  const lives = res?.life || [];
  const rows = B_LABELS.map(([label, p], i) => ({
    label, p, value: lives[i]?.time ?? (curves ? timeAtValue(curves.x, curves.sf, 1 - p) : null),
    lower: lives[i]?.lower ?? null,
  }));
  const u = unit ? ` ${unit}` : "";
  const sched = body?.schedule || [];
  return (
    <div className="detail-panel mf-l6 model-chars">
      <Panel mode="inline" compact className="model-chars-card" title="On this schedule"
             sub={<>
               These figures follow the Calculator's covariate schedule
               {sched.length ? ` (${sched.length} step${sched.length === 1 ? "" : "s"})` : ""}.
               {onCalc && <> <button type="button" className="link" onClick={onCalc}>Change it in the Calculator ›</button></>}
             </>}
             facts={[
               result.tvc?.mean && {
                 key: "mean", label: "Mean life",
                 value: res?.mean != null && Number.isFinite(Number(res.mean)) ? `${formatNumber(res.mean)}${u}` : res ? "—" : "…",
               },
             ]}>
        {body?.error && <p className="text-muted sm mf-pad">{body.error}</p>}
        {error && <p className="text-muted sm mf-pad">Couldn't evaluate the schedule: {error}</p>}
      </Panel>
      <BLivesCard life={{ b_lives: curves ? rows : [] }} level={90} pending={!res && !error} unit={unit} />
    </div>
  );
}
