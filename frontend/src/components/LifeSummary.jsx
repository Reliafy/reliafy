import { useState } from "react";
import { Link } from "react-router-dom";
import Modal from "./Modal.jsx";
import GoodnessOfFit from "./GoodnessOfFit.jsx";
import Panel from "./Panel.jsx";
import ModelNextSteps from "./ModelNextSteps.jsx";
import { Meanings, MeaningsButton, useMeanings } from "./FigureMeanings.jsx";
import { lifeMeanings } from "../figureMeanings.js";
import { formatBound, formatCount, formatDecimals, formatNumber } from "../format.js";
import { bestFitSentence, compareRows, criterionLabel, exponentialMean, medianLife, timeAtValue } from "../lifeResults.js";
import { unitInText } from "./unitText.js";
import { PARAMS, extraParamView, paramLabel } from "../paramLabels.js";
import { modelRateReadings } from "../constantRate.js";
import ScrollCue from "./ui/ScrollCue.jsx";
import { ciPct, LEVEL_TEXT, levelPct } from "../levels.js";
import { useFriendlyUnit } from "./FriendlyUnit.jsx";
import { friendlyText } from "../friendlyTime.js";
import CsvButton from "./CsvButton.jsx";
import { csvFileName } from "../csv.js";
import { paramsCsvRows } from "../modelCsv.js";
import { intervalLevel } from "../modelFrame.js";
import { oneFailureFit } from "../fewFailures.js";
import Callout from "./ui/Callout.jsx";
import { fitMethodName, fitMethodOf, otherMethodLink } from "../fitMethods.js";
import ColumnTip from "./ui/ColumnTip.jsx";

// The side panel beside a fitted life distribution's plot (#311): its
// parameters by their plain names with their intervals, the data, and a quiet
// row with what the fit says (the failure pattern or the median life) that
// opens its reading in words — the answer next to the chart, not stacked
// above the tabs. B-lives are read on the Calculator tab ("Time at
// reliability": R = 90% is the B10 life).

function distId(result) {
  if (result.distribution_id && result.distribution_id !== "best") return result.distribution_id;
  const name = String(result.distribution || "").toLowerCase();
  return Object.keys(PARAMS).find((k) => name === k || name.replace(/[^a-z]/g, "") === k) || null;
}

// A parameter with its plain label (unit included) and formatted value.
// A mixture's "alpha1", "weight2" read as "Scale α (hours), group 1",
// "Share in group 2".
function mixtureLabel(result, name) {
  const m = /^(\D+?)(\d+)$/.exec(String(name));
  if (!m || !(result.mixture > 1)) return null;
  if (m[1] === "weight") return `Share in group ${m[2]}`;
  const label = paramLabel(result.base_distribution_id, m[1], result.unit);
  return label === m[1] ? null : `${label}, group ${m[2]}`;
}

export function paramView(result, p) {
  return {
    label: mixtureLabel(result, p.name) || paramLabel(distId(result), p.name, result.unit),
    value: formatNumber(p.value),
    ci: p.ci ? `${formatNumber(p.ci[0])}–${formatNumber(p.ci[1])}` : null,
  };
}

// The time by which a fraction ``q`` of units have failed, read off the fitted
// reliability curve (null when the curve doesn't reach it).
function lifeFromCurve(result, q) {
  const c = result.functions?.curves;
  return timeAtValue(c?.x, c?.sf, 1 - q);
}

// A Weibull shape and its interval keep three figures ("1.00", not "1"): the
// interval is read against 1.
const fmtShape = (v) => formatNumber(v, { keepZeros: Math.abs(v) >= 0.001 && Math.abs(v) < 1e7 });

const HOW_CI = `${LEVEL_TEXT} intervals (two-sided). A positive parameter's interval is taken on the log scale, so it stays above zero.`;

// What kind of interval a parameter's bound is, said beside it: a Bayesian update's are credible
// intervals (bayes_life.py), never confidence bounds; a library entry's are its source's.
function boundWords(result) {
  if (result.method === "bayesian_update") return `${levelPct(result.credible_level || 0.9)} two-sided credible`;
  if (result.method === "library") return "Source's 5–95%";
  return `${ciPct(result)} two-sided`;
}

// One labelled figure beside the parameters, where the parameters alone don't show it: an
// exponential's mean life, a Rayleigh's fixed shape, otherwise the median life (B50). A Weibull
// shows only its parameters (β with its interval): no failure-pattern reading. ``label`` and
// ``short`` are the panel row; ``text`` opens on click. ``friendly`` (friendlyTime.js): a calendar
// unit to show the life in as well ("9,730 days (≈ 26.6 years)").
export function lifeFigure(result, friendly = null) {
  const v = lifeFigureText(result, friendly);
  if (!v) return null;
  return { label: v.title, short: v.short, ...v };
}

// The headline life of a fit, in its own unit: the median (B50), or for an
// exponential the mean.
export function headlineLife(result) {
  const mean = distId(result) === "exponential" ? exponentialMean(result) : null;
  if (mean != null) return mean;
  return medianLife(result, () => lifeFromCurve(result, 0.5))?.value ?? null;
}

function lifeFigureText(result, friendly) {
  const id = distId(result);
  const also = (v) => {
    const t = friendlyText(v, result.unit, friendly);
    return t ? ` (${t})` : "";
  };
  const unit = result.unit ? ` ${unitInText(result.unit)}` : "";
  const byName = Object.fromEntries((result.params || []).map((p) => [p.name, p]));
  if (id === "weibull") return null;
  if (id === "rayleigh") {
    // A Weibull with its shape fixed at 2: an assumption of the model, said as such.
    return { title: "Shape β", short: "2 (fixed)",
             text: "Rayleigh is a Weibull with its shape fixed at 2: assumed by the model, not estimated from the data." };
  }
  if (id === "exponential" && byName.failure_rate && exponentialMean(result) != null) {
    const mean = exponentialMean(result);
    const life = `${formatNumber(mean)}${unit}${also(mean)}`;
    // An updated model's mean isn't one over its λ (exponentialMean).
    const how = result.method === "bayesian_update" ? "" : Number(result.extras?.gamma) ? " (γ + 1/λ)" : " (1/λ)";
    return { title: `Mean life${how}`, short: life, text: <>Mean life{how}: <b>{life}</b></> };
  }
  // B50 from the fit when it carries its B-lives (#288); else off the curve.
  const med = medianLife(result, () => lifeFromCurve(result, 0.5));
  if (med == null) return null;
  if (med.between) {
    // Inspection data: the interval the median falls in, never a point read off the curve.
    const span = `between ${formatNumber(med.between[0])} and ${formatNumber(med.between[1])}${unit}`;
    return { title: "Median life (B50)", short: span, text: <>Median life (B50): <b>{span}</b></> };
  }
  const median = med.value;
  const life = `${formatNumber(median)}${unit}${also(median)}`;
  if (id === "lognormal") {
    // μ and σ are on log time (#292): which scale they are on is a label, not a reading.
    return { title: "Median life (B50)", short: life,
             text: <>Median life (B50, e<sup>μ</sup>): <b>{life}</b>. μ and σ are the mean and standard deviation of log(time).</> };
  }
  return { title: "Median life (B50)", short: life, text: <>Median life (B50): <b>{life}</b></> };
}

// The B10 life with its lower bound as a row of the panel: the figure most people come for, beside
// the parameters rather than only in the line above the tabs (Dec 2026).
export function b10Fact(result) {
  const life = result.life;
  const b = (life?.b_lives || []).find((x) => x.label === "B10");
  if (!b || (!b.between && b.value != null && !Number.isFinite(Number(b.value)))) return null;
  const unit = unitInText(result.unit);
  if (!b.between && b.value == null) return { key: "b10", label: "B10 life", value: "never reached" };
  const row = { key: "b10", label: `B10 life${unit ? ` (${unit})` : ""}` };
  if (b.between) return { ...row, value: `${formatNumber(b.between[0])}–${formatNumber(b.between[1])}`, bound: "between inspections" };
  const lower = b.lower != null && life.confidence
    ? formatBound(null, { lower: b.lower }, { side: "lower", level: life.confidence, credible: intervalLevel(result).credible }) : null;
  return { ...row, value: formatNumber(b.value), bound: lower || (life.bounds_note ? "no bound with this fit" : null) };
}

// The data in words: failed and still running when the caller counted them,
// otherwise the observation count.
export function dataText(result, split) {
  if (split && split.failed + split.running + split.other === result.n) {
    const parts = split.failed || !split.other ? [`${formatDecimals(split.failed)} failed`] : [];
    if (split.other) parts.push(`${formatDecimals(split.other)} found failed`);
    if (split.running) parts.push(`${formatDecimals(split.running)} running`);
    if (result.late_entry?.units) parts.push(`${formatCount(result.late_entry.units)} entered late: accounted for`);
    return parts.join(", ");
  }
  return result.n != null ? `${formatCount(result.n)} observations` : null;
}

// Every distribution on the same data, best first (#293), each with its ΔAIC.
// A Best fit carries the ranking; any other fit can run it (``compare``: () => Promise<selection>). ``onPick(id)`` (a fit not yet
// saved) refits with the chosen distribution.
// Other model kinds reuse it (accelerated life's Best fit): ``title`` and
// ``nameHeading`` name what is ranked, ``currentId`` marks the row on screen
// (else the result's distribution), and ``columns`` ([{ key, label, title,
// render(candidate) }]) add columns after ΔAIC.
export function CompareDistributions({ result, compare, onPick, title = "Compare distributions",
                                       nameHeading = "Distribution", currentId = undefined, columns = [] }) {
  const own = (result.selection?.candidates?.length || 0) > 1 ? result.selection : null;
  const [ran, setRan] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const selection = own || ran;
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      setRan(await compare());
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  if (!selection) {
    if (!compare) return null;
    return (
      <div className="compare-dists">
        <h3 className="compare-dists-title">Compare distributions</h3>
        <p className="text-muted">Fit every distribution to the same data and rank them by AIC.</p>
        <button type="button" className="secondary" onClick={run} disabled={busy}>
          {busy ? "Comparing…" : "Compare with other distributions"}
        </button>
        {error && <Callout tone="danger" className="mt-2">{error}</Callout>}
      </div>
    );
  }
  const key = selection.criterion || "aic";
  const label = criterionLabel(key);
  const current = currentId !== undefined ? currentId
    : result.distribution_id === "mixture" ? null : result.distribution_id;
  const rows = compareRows(selection.candidates, key, current);
  // Each candidate's Anderson-Darling statistic (a column added beside the ranking): how far the data
  // sit from its curve. Its p-value is the fit's own, in Goodness of fit.
  const adOf = Object.fromEntries((selection.candidates || []).filter((c) => c.ad != null).map((c) => [c.id, c.ad]));
  const hasAd = Object.keys(adOf).length > 0;
  return (
    <div className="compare-dists">
      {title && <h3 className="compare-dists-title">{title}</h3>}
      <p className="compare-sentence">{bestFitSentence(rows, label)}</p>
      {selection.summary && <p className="text-muted">{selection.summary}</p>}
      <ScrollCue className="rs-table-wrap">
        <table className="table table-compact table-numbers">
          <thead>
            <tr>
              <th>{nameHeading}</th><th>Parameters <ColumnTip about="Parameters">Number of parameters fitted</ColumnTip></th><th>{label}</th>
              <th>Δ{label}</th>
              {columns.map((c) => <th key={c.key}>{c.label} <ColumnTip about={c.label}>{c.title}</ColumnTip></th>)}
              {hasAd && <th>Anderson-Darling <ColumnTip about="Anderson-Darling">Anderson-Darling statistic: how far the data sit from each curve, tails weighted. Lower is closer.</ColumnTip></th>}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const pick = onPick && !r.current && !String(r.id).includes(":");
              return (
                <tr key={r.id} className={r.current ? "is-selected" : undefined}>
                  <td>
                    {pick ? (
                      <button type="button" className="link" onClick={() => onPick(r.id)}
                              title={`Fit ${r.name} to these data instead`}>{r.name}</button>
                    ) : r.name}
                    {r.current && <span className="text-muted xs"> · this fit</span>}
                  </td>
                  <td>{r.k ?? "—"}</td>
                  <td>{formatNumber(r.value, { sig: 5 })}</td>
                  <td>{r.delta === 0 ? "0 (lowest)" : `+${formatDecimals(r.delta, { min: 1, max: 1 })}`}</td>
                  {columns.map((c) => <td key={c.key}>{c.render(r.source)}</td>)}
                  {hasAd && <td>{adOf[r.id] != null ? formatNumber(adOf[r.id], { sig: 3 }) : "—"}</td>}
                </tr>
              );
            })}
          </tbody>
        </table>
      </ScrollCue>
      <p className="text-muted">
        Lower {label} is better.
        {hasAd ? " AIC only ranks the distributions; Anderson-Darling says how far each sits from the data (lower is closer), and Goodness of fit gives this fit's p-value." : ""}
        {onPick ? " Pick a name to fit that one instead." : ""}
      </p>
      {(selection.guidance || []).map((g) => <p key={g} className="text-muted compare-guidance">{g}</p>)}
      {selection.failed?.length > 0 && (
        <p className="text-muted">
          Couldn't fit: {selection.failed.map((f) => (f.reason ? `${f.name} (${f.reason})` : f.name)).join("; ")}.
        </p>
      )}
      {selection.left_out?.length > 0 && (
        <p className="text-muted">
          Not ranked: {selection.left_out.map((f) => `${f.name} (${f.reason})`).join("; ")}.
        </p>
      )}
    </div>
  );
}

// ``split`` ({ failed, running, other }) when the caller can count the data.
// ``compare`` / ``onPick``: see CompareDistributions. ``modelId``: the saved
// model, for "Use this model" (#294); ``onUse`` (a fit not saved yet) saves it
// first.
// ``onStats`` (the model page's frame) opens the Diagnostics tab from the
// Fit statistics row instead of a dialog; ``showUse`` false leaves "Use this
// model" to the page's header.
export default function LifeAside({ result, split = null, bestFit = false, compare = null, onPick = null,
                                   modelId = null, datasetId = null, onUse = null, onStats = null, showUse = true, name = "" }) {
  const [statsOpen, setStatsOpen] = useState(false);
  const [readingOpen, setReadingOpen] = useState(false);
  const aic = (result.gof || []).find((g) => g.id === "aic") || (result.gof || [])[0];
  const id = distId(result);
  // Shape before scale: the reading turns on the shape.
  const order = id === "weibull" || id === "loglogistic" || id === "expo_weibull" ? ["beta", "alpha", "mu"] : null;
  // From one failure the shape, the scale and the B10 have no range worth reading ("7.5e-71–1.3e70").
  const one = oneFailureFit(result, split) ? "not set by one failure" : null;
  const params = [...(result.params || [])].sort((a, b) =>
    order ? order.indexOf(a.name) - order.indexOf(b.name) : 0
  );
  const data = dataText(result, split);
  const friendly = useFriendlyUnit(result.unit, headlineLife(result));
  const reading = lifeFigure(result, friendly);
  // The method that chose the parameters, and the same data fitted the other way: a hand plot and
  // maximum likelihood give different numbers. A Bayesian update says so above its parameters already.
  const how = fitMethodOf(result);
  const other = otherMethodLink(result, datasetId);
  const method = !how && result.options?.how && result.options.how !== "MLE" && result.method !== "bayesian_update" ? result.options.how : null;
  const caveat = result.fit_warning && !result.no_finite_maximum;
  const converted = result.unit_conversion?.note;
  const warnings = (result.warnings || []).filter((w) => w !== converted);
  const nonparametric = result.kind === "nonparametric";
  const meanings = useMeanings();
  return (
    <div className="aside">
      {/* Warnings about the fit itself (a whole-line distribution's chance of failing before 0, data with no spread)
          above the numbers they're about: under them they were past the end of the column beside the plot. */}
      {caveat && <div className="life-reading caveat">{result.fit_warning}</div>}
      {warnings.map((w) => <div key={w} className="life-reading caveat">{w}</div>)}
      {/* The side column's card: a compact inline Panel, its figures as ruled rows (label left,
          value right over its bound). */}
      <Panel mode="inline" compact className="life-params" title={nonparametric ? "Estimate" : "Parameters"}
             headingLevel={3}
             aside={nonparametric ? null : (
               <span className="life-head-actions actions inline-flex justify-end gap-1">
                 {/* #292: each figure in a line, then the guide to reading a fit. */}
                 <MeaningsButton state={meanings} />
                 {params.length > 0 && (
                   <CsvButton what="the parameters" filename={csvFileName(name || result.distribution, "parameters")}
                              rows={() => paramsCsvRows({
                                params: [
                                  ...params.map((p) => ({ ...p, label: paramView(result, p).label })),
                                  ...(result.extra_params || []).map((p) => ({
                                    ...p, label: extraParamView(p.name, p.value, result.unit, formatNumber).label,
                                  })),
                                ],
                                ciLabel: intervalLevel(result).label,
                              })} />
                 )}
               </span>
             )}
             sub={result.method === "bayesian_update" && result.bayes?.label
               ? <span className="life-bayes" title={result.bayes.words || undefined}>{result.bayes.label}. {result.bayes.words}</span> : null}
             facts={[
               nonparametric && { key: "method", label: "Method", value: result.distribution },
               ...params.map((p) => {
                 const v = paramView(result, p);
                 const shape = id === "weibull" && p.name === "beta";
                 const ci = shape && p.ci ? `${fmtShape(p.ci[0])}–${fmtShape(p.ci[1])}` : v.ci;
                 return {
                   key: p.name, label: v.label, value: shape ? fmtShape(p.value) : v.value,
                   // A fitted end (Beta four-parameter, Uniform) has no interval, and says why.
                   bound: one || (ci ? `${ci} · ${boundWords(result)}` : p.ci_reason ? "no interval" : null),
                   title: p.ci_reason || result.ci_note || HOW_CI,
                 };
               }),
               ...modelRateReadings(result).map((q) => ({
                 key: q.key, label: q.label, value: q.value, bound: q.ci ? `${q.ci} · ${boundWords(result)}` : null,
                 title: q.ci ? result.ci_note || HOW_CI : undefined })),
               ...(result.extra_params || []).map((p) => {
                 const v = extraParamView(p.name, p.value, result.unit, formatNumber, p.ci);
                 return { key: p.name, label: v.label, value: v.value,
                   bound: v.ci ? `${v.ci} · ${boundWords(result)}` : null, title: v.ci ? result.ci_note || HOW_CI : undefined };
               }),
               one && b10Fact(result) ? { ...b10Fact(result), bound: one } : b10Fact(result),
               // One labelled figure the parameters don't show; its detail opens on click.
               reading && { key: "reading", label: reading.label, value: reading.short, onClick: () => setReadingOpen(true),
                            ariaHaspopup: "dialog", ariaLabel: `${reading.label}: ${reading.short}. Details` },
               data && { key: "data", label: "Data", value: data },
               how && { key: "how", label: "Fit method", value: fitMethodName(how), bound: result.mpp?.words || null },
               // "AIC (MPS)" on a fit by another method than maximum likelihood: not comparable with an MLE fit's.
               aic && { key: "aic", label: "Fit statistics", value: `${aic.label || "AIC"} ${formatNumber(aic.value, { sig: 5 })}`,
                        title: result.gof_note || undefined,
                        onClick: () => (onStats ? onStats() : setStatsOpen(true)),
                        ariaLabel: onStats ? `Fit statistics: ${aic.label || "AIC"} ${formatNumber(aic.value, { sig: 5 })}. Open Diagnostics` : undefined },
             ]}>
        {meanings.open && (
          <Meanings state={meanings} terms={lifeMeanings(id, { intervals: params.some((p) => p.ci) })}
                    guide="fit-your-first-model" anchor="reading-the-fit" />
        )}
      </Panel>
      {/* Rows converted to one unit, as their own column says: a note of what was done, not a warning. */}
      {warnings.length < (result.warnings || []).length && <p className="life-method text-muted xs">{converted}</p>}
      {showUse && <ModelNextSteps result={result} modelId={modelId} onUse={onUse} />}
      {method && <p className="life-method text-muted xs">{method} fit{result.mpp?.words ? `: ${result.mpp.words}` : ""}.</p>}
      {other && <p className="m-0 sm"><Link className="link quiet" to={other.to}>{other.label} ›</Link></p>}
      {readingOpen && reading && (
        <Modal title={reading.title} className="modal-sm reading-modal" onClose={() => setReadingOpen(false)}
               footer={<div className="row m-0 ml-auto">
                 <button type="button" onClick={() => setReadingOpen(false)}>Done</button></div>}>
          <p className="reading-text">{reading.text}</p>
        </Modal>
      )}
      {statsOpen && (
        <Modal title="Fit statistics" onClose={() => setStatsOpen(false)}
               footer={<div className="row m-0 ml-auto">
                 <button onClick={() => setStatsOpen(false)}>Done</button></div>}>
          <GoodnessOfFit gof={result.gof} n={result.n} note={result.gof_note} bestFit={bestFit || !!compare}
                         test={result.gof_test} modelId={modelId}
                         testPath={result.functions?.gof_test_path || null} />
          {result.kind === "distribution" && (
            <CompareDistributions result={result} compare={compare}
                                  onPick={onPick && ((id) => { setStatsOpen(false); onPick(id); })} />
          )}
        </Modal>
      )}
    </div>
  );
}
