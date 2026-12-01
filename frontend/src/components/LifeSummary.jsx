import { useState } from "react";
import Modal from "./Modal.jsx";
import GoodnessOfFit from "./GoodnessOfFit.jsx";
import Chip from "./ui/Chip.jsx";
import ModelNextSteps, { ReplacementLink } from "./ModelNextSteps.jsx";
import { openGuide } from "./HelpButton.jsx";
import { paramMeaning } from "../paramMeaning.js";
import { formatNumber } from "../format.js";
import { bestFitSentence, compareRows, criterionLabel, timeAtValue } from "../lifeResults.js";
import { unitInText } from "./unitText.js";
import { PARAMS, extraParamView, paramLabel } from "../paramLabels.js";
import ScrollCue from "./ui/ScrollCue.jsx";
import { ciPct } from "../levels.js";
import { useFriendlyUnit } from "./FriendlyUnit.jsx";
import { friendlyText } from "../friendlyTime.js";
import CsvButton from "./CsvButton.jsx";
import { csvFileName } from "../csv.js";
import { paramsCsvRows } from "../modelCsv.js";
import { intervalLevel } from "../modelFrame.js";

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
// verdict turns on which side of 1 they fall.
const shapeFmt = new Intl.NumberFormat("en-US", { minimumSignificantDigits: 3, maximumSignificantDigits: 3 });
const fmtShape = (v) => (Math.abs(v) >= 0.001 && Math.abs(v) < 1e7 ? shapeFmt.format(v) : formatNumber(v));

const HOW_CI = "90% intervals (two-sided). A positive parameter's interval is taken on the log scale, so it stays above zero.";

// What the fit says, as a short title and one line: the failure pattern when
// the shape says one (Weibull, exponential), otherwise the median life.
// ``label`` and ``short`` are the panel row that opens it ("Failure pattern ·
// Wear-out", "Median life · 1,240 hours"). ``friendly`` (friendlyTime.js):
// a calendar unit to show the life in as well ("9,730 days (≈ 26.6 years)").
export function verdict(result, friendly = null) {
  const v = verdictText(result, friendly);
  if (!v) return null;
  return { label: "Failure pattern", short: v.title, ...v };
}

// The headline life of a fit, in its own unit: the median (B50), or for an
// exponential the mean.
export function headlineLife(result) {
  const rate = (result.params || []).find((p) => p.name === "failure_rate")?.value;
  if (distId(result) === "exponential" && rate) return 1 / rate;
  return result.life?.b_lives?.find((b) => b.label === "B50")?.value ?? lifeFromCurve(result, 0.5);
}

function verdictText(result, friendly) {
  const id = distId(result);
  const also = (v) => {
    const t = friendlyText(v, result.unit, friendly);
    return t ? ` (${t})` : "";
  };
  const unit = result.unit ? ` ${unitInText(result.unit)}` : "";
  const byName = Object.fromEntries((result.params || []).map((p) => [p.name, p]));
  if (id === "weibull" && byName.beta) {
    const beta = byName.beta.value;
    const v = result.randomness?.verdict;
    if (v === "wear_out")
      return { title: "Wear-out", text: `β is above 1 at ${ciPct(result)} confidence: the failure rate rises with age, so preventive replacement can pay off.`,
               action: "replacement" };
    if (v === "infant_mortality")
      return { title: "Early-life failures", text: `β is below 1 at ${ciPct(result)} confidence: the failure rate falls with age, so replacing early does harm.` };
    if (v === "random" && byName.beta.ci) {
      const title = Math.abs(beta - 1) < 0.1 ? "Consistent with random failures"
        : beta > 1 ? "Borderline wear-out" : "Borderline early-life failures";
      return { title, text: "β's interval includes 1, so a constant failure rate fits these data too." };
    }
    return null;
  }
  if (id === "rayleigh") {
    // A Weibull with its shape fixed at 2: the failure rate rises in a
    // straight line with age, by assumption rather than from the data.
    return { title: "Wear-out (assumed)",
             text: "Rayleigh is a Weibull with its shape fixed at 2: the failure rate rises steadily with age, so "
               + "preventive replacement can pay off. The shape is assumed, not estimated; a Weibull fit says how "
               + "sure the data are about it.",
             action: "replacement" };
  }
  if (id === "exponential" && byName.failure_rate) {
    return {
      title: "Random failures",
      text: <>A constant failure rate: mean life <b>{formatNumber(1 / byName.failure_rate.value)}{unit}{also(1 / byName.failure_rate.value)}</b>.</>,
    };
  }
  // B50 from the fit when it carries its B-lives (#288); else off the curve.
  const median = result.life?.b_lives?.find((b) => b.label === "B50")?.value ?? lifeFromCurve(result, 0.5);
  if (median != null && id === "lognormal") {
    // μ and σ are on log time (#292): say what they mean in time.
    return {
      title: "Median life", label: "Median life", short: `${formatNumber(median)}${unit}${also(median)}`,
      text: <><b>{formatNumber(median)}{unit}{also(median)}</b> (e<sup>μ</sup>): half have failed by then. μ and σ are the
        mean and spread of log(time), not of time.</>,
    };
  }
  if (median != null) {
    return { title: "Median life", label: "Median life", short: `${formatNumber(median)}${unit}${also(median)}`,
             text: <><b>{formatNumber(median)}{unit}{also(median)}</b>: half have failed by then.</> };
  }
  return null;
}

// The data in words: failed and still running when the caller counted them,
// otherwise the observation count.
function dataText(result, split) {
  if (split && split.failed + split.running + split.other === result.n) {
    const parts = [`${split.failed.toLocaleString()} failed`];
    if (split.running) parts.push(`${split.running.toLocaleString()} running`);
    if (split.other) parts.push(`${split.other.toLocaleString()} other censored`);
    if (result.late_entry?.units) parts.push(`${result.late_entry.units.toLocaleString()} entered late: accounted for`);
    return parts.join(", ");
  }
  return result.n != null ? `${result.n.toLocaleString()} observations` : null;
}

// Every distribution on the same data, best first (#293): ΔAIC and a verdict
// in words. A Best fit carries the ranking; any other fit can run it
// (``compare``: () => Promise<selection>). ``onPick(id)`` (a fit not yet
// saved) refits with the chosen distribution.
// Other model kinds reuse it (accelerated life's Best fit): ``title`` and
// ``nameHeading`` name what is ranked, ``currentId`` marks the row on screen
// (else the result's distribution), and ``columns`` ([{ key, label, title,
// render(candidate) }]) add columns after the verdict.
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
        <div className="gofh">Compare distributions</div>
        <p className="muted-line">Fit every distribution to the same data and rank them by AIC.</p>
        <button type="button" className="secondary" onClick={run} disabled={busy}>
          {busy ? "Comparing…" : "Compare with other distributions"}
        </button>
        {error && <p className="error mt-2">{error}</p>}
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
      {title && <div className="gofh">{title}</div>}
      <p className="compare-sentence">{bestFitSentence(rows)}</p>
      {selection.summary && <p className="muted-line">{selection.summary}</p>}
      <ScrollCue className="rs-table-wrap">
        <table className="mini-table compare-table">
          <thead>
            <tr>
              <th>{nameHeading}</th><th title="Number of parameters fitted">Parameters</th><th>{label}</th>
              <th>Δ{label}</th><th>Verdict</th>
              {columns.map((c) => <th key={c.key} title={c.title}>{c.label}</th>)}
              {hasAd && <th title="Anderson-Darling statistic: how far the data sit from each curve, tails weighted. Lower is closer.">Anderson-Darling</th>}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const pick = onPick && !r.current && !String(r.id).includes(":");
              return (
                <tr key={r.id} className={r.current ? "current" : undefined}>
                  <td>
                    {pick ? (
                      <button type="button" className="link" onClick={() => onPick(r.id)}
                              title={`Fit ${r.name} to these data instead`}>{r.name}</button>
                    ) : r.name}
                    {r.current && <span className="gof-sub"> · this fit</span>}
                  </td>
                  <td>{r.k ?? "—"}</td>
                  <td>{formatNumber(r.value, { sig: 5 })}</td>
                  <td>{r.delta === 0 ? "—" : `+${r.delta.toFixed(1)}`}</td>
                  <td>
                    {r.verdict === "best" ? <Chip tone="success">Best</Chip>
                      : <span className={r.verdict === "about" ? "" : "compare-worse"}>{r.verdictLabel}</span>}
                  </td>
                  {columns.map((c) => <td key={c.key}>{c.render(r.source)}</td>)}
                  {hasAd && <td>{adOf[r.id] != null ? formatNumber(adOf[r.id], { sig: 3 }) : "—"}</td>}
                </tr>
              );
            })}
          </tbody>
        </table>
      </ScrollCue>
      <p className="muted-line">
        Lower {label} is better.{key === "neg_ll" ? "" : ` Under 2 apart, the data can't tell two ${nameHeading === "Distribution" ? "distributions" : "models"} apart.`}
        {hasAd ? " AIC only ranks the distributions; Anderson-Darling says how far each sits from the data (lower is closer), and Goodness of fit gives this fit's p-value." : ""}
        {onPick ? " Pick a name to fit that one instead." : ""}
      </p>
      {(selection.guidance || []).map((g) => <p key={g} className="muted-line compare-guidance">{g}</p>)}
      {selection.failed?.length > 0 && (
        <p className="muted-line">
          Couldn't fit: {selection.failed.map((f) => (f.reason ? `${f.name} (${f.reason})` : f.name)).join("; ")}.
        </p>
      )}
      {selection.left_out?.length > 0 && (
        <p className="muted-line">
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
                                   modelId = null, onUse = null, onStats = null, showUse = true, name = "" }) {
  const [statsOpen, setStatsOpen] = useState(false);
  const [readingOpen, setReadingOpen] = useState(false);
  const [meaningOpen, setMeaningOpen] = useState(false);
  const aic = (result.gof || []).find((g) => g.id === "aic") || (result.gof || [])[0];
  const id = distId(result);
  // Shape before scale: the reading turns on the shape.
  const order = id === "weibull" || id === "loglogistic" || id === "expo_weibull" ? ["beta", "alpha", "mu"] : null;
  const params = [...(result.params || [])].sort((a, b) =>
    order ? order.indexOf(a.name) - order.indexOf(b.name) : 0
  );
  const data = dataText(result, split);
  // "What do these mean?": each parameter in plain words, read for this fit (paramMeaning.js).
  const meanings = params.map((p) => paramMeaning(id, p.name, p.value, result.unit)).filter(Boolean);
  const friendly = useFriendlyUnit(result.unit, headlineLife(result));
  const reading = verdict(result, friendly);
  // Maximum likelihood goes without saying; another method is named.
  // A Bayesian update says so above its parameters already.
  const method = result.options?.how && result.options.how !== "MLE" && result.method !== "bayesian_update" ? result.options.how : null;
  const caveat = result.fit_warning && !result.no_finite_maximum;
  const nonparametric = result.kind === "nonparametric";
  return (
    <div className="aside">
      <div className="gof-card">
        {nonparametric ? (
          // No parameters to name (#85): the estimator and the data.
          <>
            <div className="gofh">Estimate</div>
            <div className="gofr">
              <span className="gk">Method</span>
              <span className="gv">{result.distribution}</span>
            </div>
          </>
        ) : (
          <div className="gofh life-card-head">
            <span>Parameters</span>
            <span className="life-head-actions">
              {/* #292: the guide to reading a fit, in the help drawer. */}
              <button type="button" className="link life-help" aria-expanded={meanings.length ? meaningOpen : undefined}
                      onClick={() => (meanings.length ? setMeaningOpen((o) => !o) : openGuide("fit-your-first-model"))}>
                {meaningOpen ? "Hide what these mean" : "What do these mean?"}
              </button>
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
          </div>
        )}
        {meaningOpen && meanings.length > 0 && (
          <div className="life-meanings">
            <dl>
              {meanings.map((m) => (
                <div key={m.name}><dt>{m.name}</dt><dd>{m.text}</dd></div>
              ))}
            </dl>
            <button type="button" className="link" onClick={() => openGuide("fit-your-first-model")}>Read the guide to reading a fit</button>
          </div>
        )}
        {result.method === "bayesian_update" && result.bayes?.label && (
          <p className="muted life-bayes" title={result.bayes.words || undefined}>{result.bayes.label}. {result.bayes.words}</p>
        )}
        {params.map((p) => {
          const v = paramView(result, p);
          return (
            <div className="gofr" key={p.name}>
              <span className="gk">{v.label}</span>
              <span className="gv-col">
                <span className="gv">{id === "weibull" && p.name === "beta" ? fmtShape(p.value) : v.value}</span>
                {/* A Bayesian update's are credible intervals (bayes_life.py), never confidence bounds. */}
                {v.ci && <span className="param-ci" title={result.ci_note || HOW_CI}>
                  {result.method === "bayesian_update" ? `${Math.round((result.credible_level || 0.9) * 100)}% credible`
                    : result.method === "library" ? "Source's 5–95%" : ciPct(result)} {v.ci}</span>}
              </span>
            </div>
          );
        })}
        {(result.extra_params || []).map((p) => {
          const v = extraParamView(p.name, p.value, result.unit, formatNumber);
          return (
            <div className="gofr" key={p.name}>
              <span className="gk">{v.label}</span>
              <span className="gv">{v.value}</span>
            </div>
          );
        })}
        {/* What the fit says, one quiet row; its reading in words opens on click. */}
        {reading && (
          <button type="button" className="gofr gofr-link life-reading-row" onClick={() => setReadingOpen(true)}
                  aria-haspopup="dialog" aria-label={`${reading.label}: ${reading.short}. What this means`}>
            <span className="gk">{reading.label}</span>
            <span className="gv">{reading.short} ›</span>
          </button>
        )}
        {data && (
          <div className="gofr">
            <span className="gk">Data</span>
            <span className="gv">{data}</span>
          </div>
        )}
        {aic && (
          <button type="button" className="gofr gofr-link" onClick={() => (onStats ? onStats() : setStatsOpen(true))}
                  aria-label={onStats ? `Fit statistics: AIC ${formatNumber(aic.value, { sig: 5 })}. Open Diagnostics` : undefined}>
            <span className="gk">Fit statistics</span>
            <span className="gv">AIC {formatNumber(aic.value, { sig: 5 })} ›</span>
          </button>
        )}
      </div>
      {caveat && <div className="life-reading caveat">{result.fit_warning}</div>}
      {/* Warnings about the fit itself (a whole-line distribution's chance of failing before 0, data with
          no spread): beside the numbers, not only on Diagnostics. */}
      {(result.warnings || []).map((w) => <div key={w} className="life-reading caveat">{w}</div>)}
      {showUse && <ModelNextSteps result={result} modelId={modelId} onUse={onUse} />}
      {method && <p className="life-method">{method} fit{result.mpp?.words ? `: ${result.mpp.words}` : ""}.</p>}
      {readingOpen && reading && (
        <Modal title={reading.title} className="modal-sm reading-modal" onClose={() => setReadingOpen(false)}
               footer={<div className="row m-0 ml-auto">
                 <button type="button" onClick={() => setReadingOpen(false)}>Done</button></div>}>
          <p className="reading-text">{reading.text}</p>
          {reading.action === "replacement" && <ReplacementLink result={result} modelId={modelId} onUse={onUse} />}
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
