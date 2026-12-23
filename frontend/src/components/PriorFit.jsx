import Plot from "./Plot.jsx";
import ProbabilityPlot from "./ProbabilityPlot.jsx";
import PriorRateChart from "./PriorRateChart.jsx";
import { ratesTogether } from "../constantRate.js";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import { Select, TextInput } from "./ui/Controls.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import { PickedRecord } from "./LibraryRecordPicker.jsx";
import { RecordCovariatesField } from "./LibraryParts.jsx";
import { ACCENT, BAND_FILL, MUTED } from "../plotTheme.js";
import { TRUST_CHOICES, priorEntry, trustMeans } from "../bayesUpdate.js";
import { AROUND_PARAMS, countsWords, libraryPriorWords } from "../fitDialog.js";
import { fmt, hoursIn, rangeBound } from "../explorerModels.js";
import "./RcmWorksheet.css";
import "./FitLifeModel.css";
import { paramLabel } from "../paramLabels.js";
import { formatBound, formatChanceSig, formatNumber } from "../format.js";

// A fit with a prior, shared by every place that fits one: the Explorer's "Fit a life model…"
// (FitLifeModel.jsx, a position's history) and New model's "With a prior" (FitFlow.jsx, a saved
// dataset, pasted values or a file). PriorFields is the prior's inputs; FitOutcome the answer
// (the words, the prior's curve dashed under the fitted one with its band, the numbers with their
// intervals, the reliability at an age, how it was computed). The state and the request are
// fitDialog.js's (initialFit, bodyOf, problem); the arithmetic is the server's (fit_life.py).

export const PARAM_NAMES = { weibull: ["alpha", "beta"], exponential: ["failure_rate"], lognormal: ["mu", "sigma"] };
// Their labels: a Weibull's alpha is its scale (η), beta its shape (β).
export const PARAM_WORDS = { alpha: paramLabel("weibull", "alpha"), beta: paramLabel("weibull", "beta"),
  failure_rate: paramLabel("exponential", "failure_rate"), mu: paramLabel("lognormal", "mu"), sigma: paramLabel("lognormal", "sigma") };
// How two typed bounds are taken (the server's bayes_life.about and SurPyval's between), said where they're typed.
const RANGE_READ = "The two bounds are read as a 90% range: a 5% chance of less, and 5% of more.";
const UNITS = ["hours", "days", "weeks", "months", "years"];

export function Range({ p }) {
  if (!p) return "—";
  const b = rangeBound(p);
  return <>{fmt(p.median ?? p.point)}{b ? <span className="rw-sum text-muted xs"> ({b})</span> : null}</>;
}

// The prior's inputs.
//   state, set       the fitDialog state and its setter (set(key, value))
//   kind             the prior kind in force (fitDialog.effective)
//   kinds            the kinds offered ([{value, label}]), or null to hide the choice (it's fixed)
//   onKind           (kind) => void, when the choice changes
//   trust            whether to ask how much to trust the prior
//   models           the saved models a prior can be (null while loading)
//   modelFallback    an <option> for a model the list leaves out (the row a refit opened on)
//   record, libCov   the library record picked and its covariates (LibraryParts.useRecordCovariates)
//   onPickRecord     () => void: open the library record picker
//   pickArea         a ref around the picked record (focus returns there)
//   unit             a fixed unit for typed numbers (the data's: no choice shown), or null to ask
export function PriorFields({ state, set, kind, kinds = null, onKind, trust = true, models = null, modelFallback = null,
                             record = null, libCov = null, onPickRecord, pickArea = null, unit = null }) {
  const dist = state.distribution === "best" ? "weibull" : state.distribution;
  const unitField = unit
    ? <span className="fit2-unit-fixed text-muted sm">in {unit}</span>
    : <Select aria-label="Unit" value={state.unit} onChange={(e) => set("unit", e.target.value)}>{UNITS.map((x) => <option key={x} value={x}>{x}</option>)}</Select>;
  return (
    <>
      {kinds && (
        <Select aria-label="Prior" value={kind} onChange={(e) => onKind(e.target.value)}>
          {kinds.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
        </Select>
      )}
      {trust && (
        <ChoiceChips label="How much to trust the prior" className="sm" value={state.trust} onChange={(v) => v && set("trust", v)}
                     options={TRUST_CHOICES.map((t) => ({ value: t.value, label: t.label }))} />
      )}
      {trust && trustMeans(state.trust, kind, dist) && (
        <p className="fit2-sum text-muted xs">{trustMeans(state.trust, kind, dist)}</p>
      )}
      {kind === "library" && (
        <>
          <div ref={pickArea} className="fit2-pick">
            <PickedRecord record={state.recordId ? record || { id: state.recordId } : null} onPick={onPickRecord} />
          </div>
          {state.recordId ? <p className="fit2-sum text-muted xs">{libraryPriorWords(state.distribution, record)}</p> : (
            <p className="fit2-sum text-muted xs">
              Most library records are rates (per hour, or per demand), not life models: either works. A rate per hour
              becomes a prior on life; a chance per demand takes how many demands a year first. The B10 then follows.
            </p>
          )}
          {state.recordId && record?.kind !== "life" && libCov && <RecordCovariatesField recordId={state.recordId} cov={libCov} idPrefix="fitcov" />}
          {record?.kind !== "life" && (state.distribution === "weibull" || state.distribution === "lognormal") && (
            <div className="fit2-pair">
              <TextInput inputMode="decimal" aria-label="Shape between" placeholder="Shape between (0.5)" value={state.libShape.lo || ""}
                         onChange={(e) => set("libShape", { ...state.libShape, lo: e.target.value })} />
              <TextInput inputMode="decimal" aria-label="Shape and" placeholder="and (5)" value={state.libShape.hi || ""}
                         onChange={(e) => set("libShape", { ...state.libShape, hi: e.target.value })} />
            </div>
          )}
        </>
      )}
      {kind === "around" && (
        <div className="fit2-around stack gap-1" role="group" aria-label="Around a value, between two bounds">
          <div className="fit2-around-head" aria-hidden="true"><span /><span>about</span><span>between</span><span>and</span></div>
          {AROUND_PARAMS[dist].map(([k, label]) => (
            <div key={k} className="fit2-around-row">
              <span className="fit2-around-name">{label}</span>
              {[["about", "about"], ["lo", "between"], ["hi", "and"]].map(([f, word]) => (
                <TextInput key={f} inputMode="decimal" aria-label={`${label} ${word}`} value={state.around[k]?.[f] || ""}
                           onChange={(e) => set("around", { ...state.around, [k]: { ...(state.around[k] || {}), [f]: e.target.value } })} />
              ))}
            </div>
          ))}
          <p className="fit2-sum text-muted xs">{RANGE_READ}</p>
          {unitField}
        </div>
      )}
      {kind === "model" && (
        <Select aria-label="Prior model" value={state.modelId || ""} onChange={(e) => set("modelId", e.target.value || null)}>
          <option value="">{models === null ? "Loading models…" : "Pick a Weibull, exponential or lognormal model"}</option>
          {(models || []).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          {modelFallback}
        </Select>
      )}
      {kind === "params" && (
        <div className="fit2-pair">
          <Select aria-label="Prior distribution" value={dist} onChange={(e) => set("distribution", e.target.value)}>
            <option value="weibull">Weibull</option><option value="exponential">Exponential</option><option value="lognormal">Lognormal</option>
          </Select>
          {unitField}
          {PARAM_NAMES[dist].map((k) => (
            <TextInput key={k} inputMode="decimal" aria-label={PARAM_WORDS[k]} placeholder={PARAM_WORDS[k]} value={state.params[k] || ""}
                       onChange={(e) => set("params", { ...state.params, [k]: e.target.value })} />
          ))}
          {/* A number typed with its own unit, read back in the data's. */}
          {PARAM_NAMES[dist].map((k) => priorEntry(k, state.params[k], (unit || state.unit || "").toLowerCase())?.note).filter(Boolean).map((note) => (
            <p key={note} className="fit2-sum text-muted xs">{note}</p>
          ))}
          {/* What a datasheet gives is one constant rate: which distribution takes it, and how it can be typed. */}
          {!PARAM_NAMES[dist].some((k) => state.params[k]) && (
            <p className="fit2-sum text-muted xs">
              {dist === "exponential" ? "As quoted: 6e-7 per hour, 0.6 per million hours or 600 FIT." : "For one constant failure rate, as a datasheet gives, choose Exponential."}
            </p>
          )}
        </div>
      )}
      {kind === "b10" && (
        <div className="fit2-pair">
          <TextInput inputMode="decimal" aria-label="B10 about" placeholder="B10 about" value={state.b10.value || ""} onChange={(e) => set("b10", { ...state.b10, value: e.target.value })} />
          {unitField}
          <TextInput inputMode="decimal" aria-label="Surprised under" placeholder="Surprised under" value={state.b10.low || ""} onChange={(e) => set("b10", { ...state.b10, low: e.target.value })} />
          <TextInput inputMode="decimal" aria-label="Surprised over" placeholder="Surprised over" value={state.b10.high || ""} onChange={(e) => set("b10", { ...state.b10, high: e.target.value })} />
          <p className="fit2-sum text-muted xs">{RANGE_READ.replace("two bounds", "two “surprised” values")}</p>
          {/* A datasheet's shape range goes with its B10; left empty, a wide 1.2 to 4 is assumed and said. */}
          <TextInput inputMode="decimal" aria-label="Shape from (optional)" placeholder="Shape from (optional)" value={state.shape?.low || ""} onChange={(e) => set("shape", { ...(state.shape || {}), low: e.target.value })} />
          <TextInput inputMode="decimal" aria-label="Shape to (optional)" placeholder="Shape to (optional)" value={state.shape?.high || ""} onChange={(e) => set("shape", { ...(state.shape || {}), high: e.target.value })} />
        </div>
      )}
    </>
  );
}

// The charts a fit offers: the probability plot (a plain fit's), reliability, hazard.
// A constant rate with a prior has its rates side by side instead of a flat hazard, and opens on them.
export function fitCharts(d, bayes, rates = null) {
  if (rates) return [{ value: "rate", label: "Failure rate" }, { value: "sf", label: "Reliability" }];
  return [...(d?.plot && !bayes ? [{ value: "paper", label: "Probability plot" }] : []), { value: "sf", label: "Reliability" },
    ...(d?.curves?.hf ? [{ value: "hf", label: "Hazard" }] : [])];
}

// The answer.
//   d          the preview (fit_life.fit's or fit_dataset's result)
//   priorKind  what the prior is (names the dashed curve)
//   unit       the result's unit, lower case
//   chart      "paper" | "sf" | "hf" | "rate" (null: the first that says most); onChart (chart) => void
//   download   the charts' download name
//   age        the age typed; onAge (text) => void
//   dataWords  where the data came from, for "How it was computed" ("this position's history")
//   need       a required B10 typed; onNeed (text) => void (a fit with a prior: the chance it is met)
export function FitOutcome({ d, priorKind, unit: u = "", chart, onChart, download, age, onAge, dataWords,
                             need = "", onNeed = null, asking = false, askRefused = null }) {
  // A refit for a newly typed number takes a few seconds: the box says "Calculating…" meanwhile
  // (never the answer to the number before), or why it couldn't answer.
  const typedAge = Number(age) > 0;
  const typedNeed = Number(need) > 0;
  const ageNow = asking ? null : d.at_age;
  const needNow = asking ? null : d.need;
  const pending = (typed) => typed && (asking
    ? <span className="text-muted sm wrap-anywhere" role="status">Calculating…</span>
    : askRefused ? <span className="field-error" role="alert">{askRefused}</span> : null);
  const bayes = d.method === "bayes";
  const priorName = priorKind === "class" ? "The class's own fit" : "The prior";
  const rates = bayes ? ratesTogether(d, u, priorName) : null;
  const charts = fitCharts(d, bayes, rates);
  const shownChart = charts.some((c) => c.value === chart) ? chart : rates ? "rate" : "sf";
  const priorOf = (name) => {
    const b = (d.prior || []).find((x) => x.name === name);
    return b ? <Range p={b} /> : "—";
  };
  return (
    <>
      <p className="ml-lead" role="status">{d.words}</p>
      {(d.warnings || []).map((w) => <p key={w} className="ml-stale" role="note">{w}</p>)}
      {charts.length > 1 && <SegmentedControl size="sm" label="What to plot" value={shownChart} onChange={onChart} options={charts} />}
      {shownChart === "paper" && d.plot ? (
        <ProbabilityPlot plot={d.plot} unit={u} download={`${download} — probability plot`} />
      ) : shownChart === "rate" ? (
        <PriorRateChart rates={rates} download={`${download} — failure rate`} />
      ) : d.curves?.x && (
        <Plot data={shownChart === "hf" ? [
          ...(d.curves.baseline_hf ? [{ x: d.curves.x, y: d.curves.baseline_hf, mode: "lines", line: { color: MUTED, width: 1.5, dash: "dash" },
            name: priorName }] : []),
          { x: d.curves.x, y: d.curves.hf, mode: "lines", line: { color: ACCENT, width: 2 }, name: bayes ? "Fitted with the prior" : "Hazard rate" },
        ] : [
          ...(d.curves.sf_lower && d.curves.sf_upper ? [
            { x: d.curves.x, y: d.curves.sf_upper, mode: "lines", line: { width: 0 }, hoverinfo: "skip", showlegend: false },
            { x: d.curves.x, y: d.curves.sf_lower, mode: "lines", line: { width: 0 }, fill: "tonexty", fillcolor: BAND_FILL,
              name: bayes ? "90% credible band" : "90% confidence band", hoverinfo: "skip" },
          ] : []),
          ...(d.curves.baseline_sf ? [{ x: d.curves.x, y: d.curves.baseline_sf, mode: "lines", line: { color: MUTED, width: 1.5, dash: "dash" },
            name: priorName }] : []),
          { x: d.curves.x, y: d.curves.sf, mode: "lines", line: { color: ACCENT, width: 2 }, name: bayes ? "Fitted with the prior" : "Fitted" },
        ]} layout={{ height: 320, xaxis: { title: { text: `Age${u ? ` (${u})` : ""}` } },
          // A hazard per hour can be 1e-7: ticks to 3 significant figures (not "5.0049999999e-8").
          yaxis: shownChart === "hf" ? { title: { text: "Hazard rate" }, rangemode: "tozero", tickformat: ".3~g" } : { title: { text: "Reliability" }, range: [0, 1.02] } }}
              download={`${download} — life model`} />
      )}
      <div className="maint-scroll fit2-numbers">
        <table className="table">
          {/* A Bayesian fit names each point's kind over its column: medians, before the data and after. The
              mean life alone is the posterior's mean (SurPyval's mean() and quantile_cri(point=True)), said beside it. */}
          <thead><tr><th />{bayes && <th className="num">Prior: median</th>}<th className="num">{bayes ? "Fitted: posterior median" : "Value"} ({d.interval_label})</th></tr></thead>
          <tbody>
            {d.posterior.map((p) => (
              <tr key={p.name}>
                <td>{PARAM_WORDS[p.name] || p.label}</td>
                {bayes && <td className="num">{priorOf(p.name)}</td>}
                <td className="num"><Range p={p} /></td>
              </tr>
            ))}
            {rates && hoursIn(u) && (
              <tr>
                <td>{rates.label}</td>
                <td className="num">{rates.rows.find((r) => r.name === priorName)?.text || "—"}</td>
                <td className="num">{rates.rows.at(-1).text}</td>
              </tr>
            )}
            {d.b10 && <tr><td>B10 life{u ? ` (${u})` : ""}</td>{bayes && <td className="num">{priorOf("B10")}</td>}<td className="num"><Range p={d.b10} /></td></tr>}
            {d.mean && <tr><td>Mean life{u ? ` (${u})` : ""}</td>{bayes && <td className="num">{priorOf("mean")}</td>}
              <td className="num"><Range p={d.mean} />{bayes && <span className="rw-sum text-muted xs"> posterior mean</span>}</td></tr>}
          </tbody>
        </table>
      </div>
      <div className="fit2-age">
        <label htmlFor="fit2-age">Reliability at</label>
        <TextInput id="fit2-age" inputMode="decimal" value={age} onChange={(e) => onAge(e.target.value)} placeholder="an age" aria-label="Reliability at an age" />
        <span>{u}</span>
        {pending(typedAge)}
        {ageNow && (
          <span className="fit2-age-r">
            {(() => {
              const chance = (n) => formatChanceSig(n, { sig: 3 });
              const a = d.at_age;
              // A Bayesian fit's reliability is the posterior predictive (the posterior mean of R(t)).
              const kind = bayes ? `R(${formatNumber(a.age)}${u ? ` ${u}` : ""}), posterior predictive: ` : "";
              return kind + (a.upper != null
                ? formatBound(a.reliability, { lower: a.lower, upper: a.upper }, { form: "sentence", fmt: chance, credible: bayes })
                : formatBound(a.reliability, { lower: a.lower }, { side: "lower", form: "sentence", fmt: chance, credible: bayes }));
            })()}
          </span>
        )}
      </div>
      {bayes && onNeed && (
        <div className="fit2-age">
          <label htmlFor="fit2-need">Chance B10 is at least</label>
          <TextInput id="fit2-need" inputMode="decimal" value={need} onChange={(e) => onNeed(e.target.value)} placeholder="a required life" aria-label="Required B10 life" />
          <span>{u}</span>
          {pending(typedNeed)}
          {needNow?.chance != null && (
            <span className="fit2-age-r">
              <b>{Math.round(needNow.chance * 100)}%</b> (posterior)
            </span>
          )}
          {needNow && needNow.chance == null && (
            <span className="text-muted sm wrap-anywhere" role="status">This fit can&apos;t give that chance: read the B10&apos;s bound above instead.</span>
          )}
        </div>
      )}
      <p className="text-muted xs fit2-how wrap-anywhere">
        How it was computed: {bayes ? `Bayesian (the prior updated by the data), prior: ${d.baseline?.name || "—"}` : "maximum likelihood"};
        {" "}{countsWords(d.counts)} in {dataWords}.
        {d.prior_note ? ` ${d.prior_note}` : ""}
      </p>
    </>
  );
}
