import Plot from "./Plot.jsx";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import { COLORWAY, referenceShape, lineDash } from "../plotTheme.js";
import { formatBound, formatDecimals, formatNumber, formatWithUnit } from "../format.js";
import { unitInText } from "./unitText.js";
import { LEVEL_TEXT } from "../levels.js";
import { CardHeader } from "./ui/Card.jsx";
import Swatch from "./ui/Swatch.jsx";

// Item A and B take the theme's first two series colours (the form uses them too).
export const COLORS = { a: COLORWAY[0], b: COLORWAY[1] };

// Lives to 4 significant figures (1,479, not 1479.4).
const fmt = (v) => (v == null ? "—" : formatNumber(v, { sig: 4 }));
// A life with its one-sided lower bound, where the saved model gives one.
const withLower = (v, lo) => (v == null ? "—" : formatBound(v, { lower: lo }, { side: "lower", form: "sentence", fmt }));

const METRICS = [
  { id: "b10", label: "B10 life" },
  { id: "median", label: "Median" },
  { id: "mttf", label: "MTTF" },
];

// The window of the non-parametric restricted means ("5,076 hours"; each side's when they differ).
export function restrictedTo(result, unit) {
  const us = unit ? ` ${unit}` : "";
  const taus = ["a", "b"].filter((k) => result[k].metrics.mttf_tau != null)
    .map((k) => ({ label: result[k].label, tau: result[k].metrics.mttf_tau }));
  if (!taus.length) return "the last observed time";
  if (taus.length === 2 && taus[0].tau !== taus[1].tau) {
    return taus.map((t) => `${fmt(t.tau)}${us} (${t.label})`).join(" and ");
  }
  return `${fmt(taus[0].tau)}${us}`;
}

const fmtP = (p) => (p == null ? "—" : p < 1e-4 ? p.toExponential(2) : formatDecimals(p, { min: 4, max: 4 }));

// Presentational renderer for a two-model comparison result — used by the live
// tool and by saved analyses. The medians, the log-rank p-value and any
// crossing as tiles, the reliability curves, then the metric table and the
// difference tests under Details. ``actions`` (the live tool's Save) sits
// with the answer.
export default function CompareResult({ result, name = null, actions = null }) {
  const u = result?.unit ? ` (${result.unit})` : "";
  const unit = result?.unit ? unitInText(result.unit) : "";
  const traces = ["a", "b"].map((k, i) => ({
    x: result.time, y: result[k].sf, mode: "lines", type: "scatter",
    line: { color: COLORS[k], width: 2, dash: lineDash(i) }, name: result[k].label, connectgaps: false,
  }));
  const xc = result.verdict.crossover_time;
  const layout = {
    height: 420,
    showlegend: true,
    xaxis: { title: { text: `Time${u}` } },
    yaxis: { title: { text: "Reliability, R(t)" }, range: [0, 1.02] },
    shapes: xc == null ? [] : [referenceShape({ x: xc, line: { dash: "dot" } })],
  };

  const tests = result.tests;
  const tested = tests?.available;
  const primary = tested ? tests.results.find((r) => r.id === tests.primary) || tests.results[0] : null;
  const restricted = result.a.metrics.mttf_restricted || result.b.metrics.mttf_restricted;
  const stats = [
    { label: `Median, ${result.a.label}`, value: formatWithUnit(result.a.metrics.median, unit) },
    { label: `Median, ${result.b.label}`, value: formatWithUnit(result.b.metrics.median, unit) },
    primary && { label: "Log-rank p-value", value: fmtP(primary.p_value) },
    xc != null && { label: "Curves cross at", value: `≈ ${formatWithUnit(xc, unit)}` },
  ].filter(Boolean);

  return (
    <>
      <ResultSummary
        tone={tested && tests.caveat ? "caveat" : "neutral"}
        stats={stats}
      >
        {tested && tests.caveat ? tests.caveat : null}
      </ResultSummary>
      {actions && <div className="rs-actions">{actions}</div>}

      <Plot data={traces} layout={layout} download={`${name || `${result.a.label} vs ${result.b.label}`} — reliability`} />

      <ResultDetails>
        <div className="table-scroll mt-4">
          <table className="table table-numbers">
            <thead>
              <tr>
                <th>Metric{u}</th>
                <th><Swatch color={COLORS.a}>{result.a.label}</Swatch></th>
                <th><Swatch color={COLORS.b}>{result.b.label}</Swatch></th>
              </tr>
            </thead>
            <tbody>
              {METRICS.map((m) => {
                const va = result.a.metrics[m.id];
                const vb = result.b.metrics[m.id];
                return (
                  <tr key={m.id}>
                    <td>{m.label}{m.id === "mttf" && restricted ? " *" : ""}</td>
                    <td className={va != null && vb != null && va >= vb ? "strategy-best" : ""}>{withLower(va, result.a.lower?.[m.id])}</td>
                    <td className={va != null && vb != null && vb > va ? "strategy-best" : ""}>{withLower(vb, result.b.lower?.[m.id])}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {(result.a.lower || result.b.lower) && (
          <p className="text-muted sm mt-1 mb-0">
            Lower bounds ({LEVEL_TEXT} one-sided) come from the saved model&apos;s own fit.
            {["a", "b"].filter((k) => result[k].credible).map((k) => (
              ` ${result[k].label}: credible bounds and posterior values from its Bayesian update.`
            )).join("")}
          </p>
        )}
        {restricted && (
          <p className="text-muted sm mt-1 mb-0">
            * MTTF from non-parametric data is a restricted mean: the area under the
            Kaplan–Meier curve from 0 to {restrictedTo(result, unit)}. It can understate
            the true mean when the data is censored.
          </p>
        )}

        {tested ? (
          <div className="compare-tests">
            <CardHeader level={3} spaced title="Test of difference (log-rank)" />
            <table className="table table-numbers">
              <thead>
                <tr><th>Test</th><th>χ² statistic</th><th>dof</th><th>p-value</th></tr>
              </thead>
              <tbody>
                {tests.results.map((r) => (
                  <tr key={r.id}>
                    <td>{r.label}{r.id === tests.primary ? " ★" : ""}</td>
                    <td>{fmt(r.statistic)}</td>
                    <td>{r.dof}</td>
                    <td className={r.p_value < tests.alpha ? "strategy-best" : ""}>{fmtP(r.p_value)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="text-muted sm mt-1 mb-0">
              H₀: the two have the same survival distribution; significance level
              α = {tests.alpha}. Gehan–Wilcoxon weights early differences;
              Tarone–Ware is in between.
            </p>
          </div>
        ) : (
          tests && <p className="text-muted sm mt-1 mb-0">{tests.reason}</p>
        )}
      </ResultDetails>
    </>
  );
}
