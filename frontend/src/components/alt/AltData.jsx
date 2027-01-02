// The Data tab of an accelerated life model: what it was fitted to (each
// tested level with its units, failures and fitted life), how it was fitted,
// and every parameter with its interval.
import { Link } from "react-router-dom";
import { ScrollCard, TablePanel } from "../model/ModelLayouts.jsx";
import Panel from "../Panel.jsx";
import { formatCount, formatNumber, formatReadable } from "../../format.js";
import { shapeParam, stressName } from "../../altFrame.js";
import { unitInText } from "../unitText.js";
import { ciPct } from "../../levels.js";

// "85.9–203", or "−0.862 to −0.366" where a dash would read as a minus.
const ci = (pair) => {
  if (!Array.isArray(pair) || pair.length !== 2) return "—";
  const [lo, hi] = pair;
  const b = hi == null ? "∞" : formatReadable(hi, { sig: 4 });
  return lo < 0 || (hi != null && hi < 0) ? `${formatReadable(lo, { sig: 4 })} to ${b}` : `${formatReadable(lo, { sig: 4 })}–${b}`;
};

export default function AltData({ results, datasetId }) {
  const r = results || {};
  const unit = r.unit ? unitInText(r.unit) : "";
  const levels = r.levels || [];
  const hasFailures = levels.some((l) => Number.isFinite(l.failures));
  const shape = shapeParam(r);
  const counts = [
    ["Observations", r.n],
    ["Failed", r.n_failures],
    ["Still running", Number.isFinite(r.n_failures) && Number.isFinite(r.n) ? r.n - r.n_failures : null],
    ["Tested levels", levels.length],
  ];
  return (
    <TablePanel
      className="mf-l5-wide"
      main={
        <>
          <ScrollCard title="Each tested level" sub="its units and the life the model gives it">
            <table className="table table-compact">
              <thead>
                <tr>
                  {(r.stresses || []).map((s) => <th key={s.key} className="mf-num">{stressName(s)}</th>)}
                  <th className="mf-num">Units</th>
                  {hasFailures && <th className="mf-num">Failed</th>}
                  <th className="mf-num">Life{unit ? ` (${unit})` : ""}</th>
                </tr>
              </thead>
              <tbody>
                {levels.map((l, i) => (
                  <tr key={i}>
                    {(l.stress || []).map((v, j) => <td key={j} className="mf-num">{formatNumber(v, { sig: 5 })}</td>)}
                    <td className="mf-num">{l.n}</td>
                    {hasFailures && <td className="mf-num">{l.failures ?? "—"}</td>}
                    <td className="mf-num">{formatNumber(l.characteristic_life, { sig: 4 })}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="text-muted sm mf-pad">Life is the characteristic life: the {r.distribution === "Weibull" ? "time by which 63.2% have failed" : "life parameter"} at that level.</p>
          </ScrollCard>
          <ScrollCard title="Every parameter" sub={`with ${ciPct(results, 0.9)} intervals`}>
            <table className="table table-compact">
              <thead><tr><th>Parameter</th><th className="mf-num">Estimate</th><th className="mf-num">{ciPct(results, 0.9)} interval</th></tr></thead>
              <tbody>
                {(r.params || []).map((p, i) => (
                  <tr key={p.name}>
                    <td>{i === 0 && shape ? shape.label : p.name}</td>
                    <td className="mf-num">{formatReadable(p.value, { sig: 4 })}</td>
                    <td className="mf-num">{ci(p.ci)}</td>
                  </tr>
                ))}
                {(r.coefficients || []).map((c) => (
                  <tr key={`c-${c.name}`}>
                    <td>{c.name} <span className="text-muted xs">(life-stress)</span></td>
                    <td className="mf-num">{formatReadable(c.value, { sig: 4 })}</td>
                    <td className="mf-num">{ci(c.ci)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="text-muted sm mf-pad">
              Wald intervals. The Calculator gives likelihood-ratio
              {(r.bounds_methods || []).includes("bootstrap") ? " and bootstrap" : ""} bounds at your use stress.
            </p>
          </ScrollCard>
        </>
      }
      side={
        <>
          <Panel mode="inline" compact className="mf-flex-none" title="What it was fitted to"
                 aside={datasetId && <Link className="link" to={`/data/${datasetId}`}>Open the dataset ›</Link>}
                 facts={[
                   ...counts.filter(([, v]) => Number.isFinite(v)).map(([k, v]) => ({ key: k, label: k, value: formatCount(Number(v)) })),
                   ...(r.stresses || []).map((s, j) => ({
                     key: `s-${s.key || j}`, label: `Stress ${j + 1}`,
                     value: <>{stressName(s)}{s.column && s.column !== s.label ? <span className="text-muted xs"> · column {s.column}</span> : null}</>,
                   })),
                   r.unit && { key: "unit", label: "Time unit", value: unit },
                 ]} />
          <Panel mode="inline" compact className="mf-flex-none" title="How it was fitted">
            <p className="text-muted sm mf-pad">
              A {r.distribution} distribution whose life follows the {r.life_model} life-stress model, with one
              {r.distribution_id === "exponential" ? " failure rate per level" : " shape at every stress"}, fitted by
              maximum likelihood.
              {r.interval_censored ? " Inspection data: each failure lies between two inspections." : ""}
            </p>
            {[...(r.unit_warnings || []), ...(r.fit_warnings || [])].map((w) => <p className="text-muted sm mf-pad" key={w}>{w}</p>)}
          </Panel>
        </>
      }
    />
  );
}
