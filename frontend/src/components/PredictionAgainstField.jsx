import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { getFieldRate } from "../api.js";
import { countsProblem, totalTime } from "../constantRate.js";
import { againstField, fieldModelPath } from "../predictions.js";
import { keepField, lastField } from "../fieldMemory.js";
import { LEVEL_TEXT } from "../levels.js";
import { ACCENT, DATA_INK, INK, referenceShape } from "../plotTheme.js";
import { formatNumber } from "../format.js";
import Plot from "./Plot.jsx";
import Button from "./ui/Button.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { InlineError } from "./ui/Callout.jsx";

// The two rates on one scale, in FIT: the prediction (and a line down from it) against the field's rate with its
// 90% interval, so a reader sees at a glance whether the interval reaches the prediction.
function RatesChart({ chart, name }) {
  const { predicted, rate, lower, upper } = chart;
  const fit = (v) => `${formatNumber(v, { sig: 4 })} FIT`;
  const data = [{
    type: "scatter", mode: "markers+text", textposition: ["middle right", "top center"], x: [predicted, rate], y: ["Predicted", "Field"], cliponaxis: false,
    marker: { color: [INK, ACCENT], size: 11, symbol: ["diamond", "square"] },
    error_x: { type: "data", symmetric: false, color: DATA_INK, thickness: 1.5, width: 6, array: [0, upper - rate], arrayminus: [0, rate - lower] },
    text: [`  ${fit(predicted)}`, fit(rate)],
    customdata: [fit(predicted), `${fit(rate)} (${formatNumber(lower, { sig: 4 })} to ${formatNumber(upper, { sig: 4 })})`],
    hovertemplate: "%{y}: %{customdata}<extra></extra>",
  }];
  const layout = {
    height: 220, showlegend: false, margin: { l: 10, r: 20, t: 10, b: 44 },
    xaxis: { title: { text: "Failure rate (FIT, per billion hours)" }, range: [0, 1.06 * Math.max(predicted, upper)] },
    yaxis: { type: "category", automargin: true, range: [1.6, -0.6], showgrid: false, ticks: "" },
    shapes: [referenceShape({ x: predicted, line: { dash: "dot" } })],
  };
  return <Plot data={data} layout={layout} download={`${name || "Prediction"} — against the field`} />;
}

// Under a saved prediction: the failures seen in the field over the running time they were seen in, beside the
// predicted rate in the same units (per million hours, FIT, MTBF), with the field's exact interval. What was
// typed is kept in the address (?failures=11&hours=9100000) and for this browser tab, so a link, Back or the menu
// shows it again; nothing is saved.
export default function PredictionAgainstField({ results, name = "", id = null }) {
  const [params, setParams] = useSearchParams();
  // The address first; without it (back through the menu), what was last compared in this tab.
  const [kept] = useState(() => (params.get("failures") ? null : lastField(id)));
  const asked = { failures: params.get("failures") || kept?.failures || "", time: params.get("hours") || kept?.hours || "" };
  const [typed, setTyped] = useState(asked);
  const [field, setField] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const last = useRef(0);

  const work = useCallback(async (failures, hours) => {
    const n = ++last.current;
    setBusy(true);
    setError(null);
    try {
      const got = await getFieldRate(failures, hours);
      if (n === last.current) { setField(got); keepField(id, { failures: String(failures), hours: String(hours) }); }
    } catch (e) {
      if (n === last.current) { setField(null); setError(e.message); }
    }
    if (n === last.current) setBusy(false);
  }, [id]);
  useEffect(() => {
    if (asked.failures && asked.time) work(asked.failures, asked.time);
  }, [asked.failures, asked.time, work]);

  const hours = totalTime(typed.time, "hours");
  const bad = countsProblem(typed.failures);
  const ready = String(typed.failures).trim() !== "" && !bad && hours > 0;
  const go = (e) => {
    e.preventDefault();
    if (!ready) return;
    const next = new URLSearchParams(params);
    next.set("failures", String(Number(typed.failures)));
    next.set("hours", String(hours));
    setParams(next, { replace: true });
  };
  const seen = againstField(results, field);
  const model = fieldModelPath(field, name);
  return (
    <section className="pred-block stack gap-3" aria-label="Against the field" data-testid="prediction-field">
      <h3 className="m-0">Against the field</h3>
      <form className="cluster gap-3 pred-field-form" onSubmit={go}>
        <Field size="compact" label="Failures seen" error={bad}>
          <TextInput inputMode="numeric" value={typed.failures} onChange={(e) => setTyped((t) => ({ ...t, failures: e.target.value }))} />
        </Field>
        <Field size="compact" label="Total running time">
          <QuantityInput type="text" chars={11} suffix="hours" placeholder="e.g. 4.2 million" value={typed.time}
                         onChange={(v) => setTyped((t) => ({ ...t, time: v }))} />
        </Field>
        <Button type="submit" variant="secondary" size="sm" disabled={!ready || busy}>{busy ? "Comparing…" : "Compare"}</Button>
      </form>
      {error && <InlineError>{error}</InlineError>}
      {seen && (
        <>
          <div className="pred-field-pair">
            <div className="pred-field-chart"><RatesChart chart={seen.chart} name={name} /></div>
          <div className="maint-scroll pred-field-scroll">
            <table className="table table-numbers">
              <thead>
                <tr>
                  <th>Failure rate</th>
                  <th>Predicted<span className="th-unit">parts count</span></th>
                  <th>Field<span className="cell-range">{seen.failures} in {seen.hours}</span></th>
                </tr>
              </thead>
              <tbody>
                {seen.rows.map((r) => (
                  <tr key={r.key}>
                    <th scope="row">{r.label}{r.unit && <span className="text-muted sm cell-range">{r.unit}</span>}</th>
                    <td>{r.predicted}</td>
                    <td>{r.field.value}{r.field.range && <span className="text-muted sm cell-range">({r.field.range})</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          </div>
          <p className="text-muted sm m-0">
            In brackets: exact {LEVEL_TEXT} two-sided intervals (chi-square), for a constant rate watched for a set time: the range chance alone allows. The predicted rate has no interval.
            {model && <>{" "}To use the field rate in a diagram or a forecast, <Link to={model}>enter it as a model</Link>.</>}
          </p>
        </>
      )}
    </section>
  );
}
