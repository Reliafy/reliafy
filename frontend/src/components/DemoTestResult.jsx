import { useEffect, useRef, useState } from "react";
import Plot from "./Plot.jsx";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import { formatNumber, formatPercentDecimals, formatWithUnit } from "../format.js";
import { unitInText } from "./unitText.js";
import { ACCENT, COLORWAY, DANGER, INK, SUCCESS, SURFACE, fitLine, optimumMarker, sentence, withAlpha } from "../plotTheme.js";
import { bLabel } from "../requirement.js";
import "./Requirement.css";
import { CardHeader } from "./ui/Card.jsx";
import FinishedTestResult from "./FinishedTestResult.jsx";

// Series colours by allowed failures: the theme's order, never cycled (there
// are at most five columns).
const SERIES = COLORWAY;

const pct = (p, dp = 1) => (p == null ? "—" : formatPercentDecimals(p, { decimals: dp, trim: true }));
// An input percentage as given: 0.999 → "99.9%", never rounded up to 100%.
const pctIn = (p) => (p == null ? "—" : formatPercentDecimals(p, { decimals: 4, trim: true }));
const failuresLabel = (f) => `${f} failure${f === 1 ? "" : "s"}`;
// The target is where the consumer's risk is read (red), the good design the
// producer's (green).
const OC_POINT_COLOURS = { Target: DANGER, "Good design": SUCCESS };

// The test's operating characteristic (#223): the chance of passing against
// the design's true reliability (or MTBF), with the target and the good
// design marked — where the consumer's and producer's risks are read.
function OcCurve({ result }) {
  const oc = result.oc_curve;
  if (!oc || !oc.x?.length) return null;
  const isMtbf = oc.x_kind === "mtbf";
  const u = result.unit ? ` (${result.unit})` : "";
  const xs = isMtbf ? oc.x : oc.x.map((x) => x * 100);
  const xFmt = isMtbf ? "%{x:,.4~g}" : "%{x:.4~g}%";
  const traces = [
    fitLine({
      name: "Chance of passing",
      showlegend: false,
      x: xs,
      y: oc.pass_probability,
      hovertemplate: `${xFmt}: passes %{y:.1%}<extra></extra>`,
    }),
    ...(oc.points || []).map((pt) => ({
      type: "scatter",
      mode: "markers",
      name: `${pt.label}: passes ${pct(pt.pass_probability)}`,
      x: [isMtbf ? pt.x : pt.x * 100],
      y: [pt.pass_probability],
      cliponaxis: false,
      marker: { size: 11, color: OC_POINT_COLOURS[pt.label] || INK, line: { color: SURFACE, width: 2 } },
      hovertemplate: `${pt.label}: ${xFmt}, passes %{y:.1%}<extra></extra>`,
    })),
  ];
  const layout = {
    height: 360,
    showlegend: true,
    xaxis: {
      title: { text: isMtbf ? `True MTBF${u}` : "True reliability over one mission (%)" },
      nticks: 7,
    },
    yaxis: {
      title: { text: "Chance of passing" },
      range: [0, 1.04],
      tickformat: ".0%",
    },
  };
  return (
    <>
      <CardHeader level={3} spaced title="Operating characteristic" />
      <p className="text-muted sm mt-1 mb-0">
        The chance a design passes this test against its true {isMtbf ? "MTBF" : "reliability"}. At the target it
        is the consumer’s risk; one minus it at the good design is the producer’s risk.
      </p>
      <WhenShown>
        <Plot data={traces} layout={layout} download="Demonstration test — chance of passing" />
      </WhenShown>
    </>
  );
}

// Mounts its children once it has a width: a chart folded under Details is
// drawn when the fold opens, at the right size.
function WhenShown({ children }) {
  const ref = useRef(null);
  const [shown, setShown] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || shown) return undefined;
    if (typeof ResizeObserver === "undefined") { setShown(true); return undefined; }
    const ro = new ResizeObserver(() => { if (el.offsetWidth > 0) setShown(true); });
    ro.observe(el);
    return () => ro.disconnect();
  }, [shown]);
  return <div ref={ref}>{shown && children}</div>;
}

// What the plan demonstrates, and the producer's risk, as one muted line of labelled figures.
function planNote(result, unit) {
  const conf = pctIn(result.confidence);
  const target = result.method === "mtbf"
    ? `MTBF ≥ ${formatWithUnit(result.mtbf, unit)}`
    : result.b_life != null
    ? `${bLabel(result.b_life)} ≥ ${formatWithUnit(result.mission_time, unit)}`
    : result.mission_time != null
    ? `≥ ${pctIn(result.reliability)} reliability over ${formatWithUnit(result.mission_time, unit)}`
    : `≥ ${pctIn(result.reliability)} mission reliability`;
  // The pass chance at the target is a tile; the fail chance at the design's own figure stays here.
  let risks = "";
  if (result.consumer_risk != null && result.pass_probability != null) {
    const good = result.method === "mtbf"
      ? `MTBF ${formatWithUnit(result.design_mtbf, unit)}`
      : `${pctIn(result.design_reliability)} reliability`;
    risks = ` · Fail chance at ${good}: ${pct(result.producer_risk ?? 1 - result.pass_probability)}`;
  }
  // #295: where β came from, and which end of its interval.
  const from = result.shape_model
    ? result.shape_sensitivity?.uses === "lower"
      ? ` (lower bound, from ${result.shape_model})`
      : ` (from ${result.shape_model})`
    : "";
  const shape = result.method !== "mtbf" && result.test_multiple !== 1 && result.shape != null
    ? ` · Weibull shape β: ${formatNumber(result.shape)}${from}`
    : "";
  return `Demonstrates: ${target} at ${conf} confidence${shape}${risks}.`;
}

// A test length the plan requires, at 4 significant figures rounded up: running the time shown
// never falls short of the exact requirement (1,944.9 hours → "1,945", never "1,940").
export const REQUIRED = { sig: 4, round: "up" };

// Presentational renderer for a demonstration-test plan — used by the live
// tool, saved analyses and the public link (stored payload, no refetch).
// The plan as tiles, with what it demonstrates and its risks in one muted line
// of labelled figures (#313: said once), the trade-off chart, then the
// trade-off table, operating characteristic and assumptions under Details.
// ``actions`` (the live tool's Save) sits with the answer. ``timeNote``: each unit's time at an adjusted model's original conditions.
export default function DemoTestResult(props) {
  return props.result?.finished ? <FinishedTestResult {...props} /> : <DemoTestPlan {...props} />;
}

// The plan if the true shape is a quarter lower or higher than assumed.
function OtherShapes({ rows, unit, timeUnit }) {
  const units = rows[0].units != null;
  return (
    <>
      <CardHeader level={3} spaced title="If the shape is different" />
      <div className="demo-table-wrap mt-4">
        <table className="table table-numbers">
          <thead>
            <tr><th>Weibull shape β</th><th>Reliability this plan shows</th><th>{units ? "Units needed" : "Test time per unit needed"}</th></tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.shape} className={r.assumed ? "is-selected" : undefined}>
                <td>{formatNumber(r.shape)}{r.assumed ? " (assumed)" : ""}</td>
                <td>{pct(r.demonstrated)}</td>
                <td>{units ? formatNumber(r.units, { sig: 7 }) : timeUnit ? formatWithUnit(r.test_time, unit, REQUIRED) : `${formatNumber(r.test_time, REQUIRED)} missions`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function DemoTestPlan({ result, actions = null, timeNote = null }) {
  const unit = result.unit ? unitInText(result.unit) : "";
  const t = result.tradeoff || { failures: [], rows: [] };
  const isMtbf = result.method === "mtbf";
  const isUnitsCell = t.solve_for === "units";
  // A required test length is never shown below the exact value: rounded up (TQE-J09).
  const cell = (v) => (v == null ? "—" : formatNumber(v, isUnitsCell ? { sig: 7 } : REQUIRED));
  // Units × the time each runs (a row's x, in the mission's unit): the oven or rig time.
  const total = (n, x) => (!isMtbf && isUnitsCell && n != null && x != null && result.mission_time != null
    ? formatWithUnit(n * x, unit, REQUIRED) : null);
  const planCol = t.failures.indexOf(result.failures);

  // Chart: one line per allowed-failures count against test length (or
  // units on test); a bar per allowed-failures count when there's one row.
  const lineRows = t.rows.filter((r) => r.x != null);
  const asLines = !isMtbf && lineRows.length > 1;
  let traces;
  let layoutAxes;
  if (asLines) {
    traces = t.failures.map((f, j) => ({
      type: "scatter",
      mode: "lines+markers",
      name: failuresLabel(f),
      x: lineRows.map((r) => r.x),
      y: lineRows.map((r) => r.values[j]),
      line: { color: SERIES[j], width: 2 },
      marker: { size: 7, color: SERIES[j] },
      connectgaps: false,
      hovertemplate: `%{x:,.4~g}: %{y:,.4~g}<extra>${failuresLabel(f)}</extra>`,
    }));
    const sel = lineRows.find((r) => r.selected);
    if (sel && planCol >= 0 && sel.values[planCol] != null) {
      traces.push(optimumMarker({
        name: "This plan",
        x: [sel.x],
        y: [sel.values[planCol]],
        marker: { size: 12 },
        hovertemplate: "This plan: %{y:,.4~g}<extra></extra>",
      }));
    }
    layoutAxes = {
      xaxis: { title: { text: sentence(t.x_label) } },
      yaxis: { title: { text: sentence(t.value_label) }, rangemode: "tozero" },
    };
  } else {
    const row = t.rows.find((r) => r.selected) || t.rows[0];
    traces = row
      ? [{
          type: "bar",
          x: t.failures.map((f) => String(f)),
          y: row.values,
          marker: {
            // This plan's bar is the accent; the alternatives a tint of it.
            color: t.failures.map((f) => (f === result.failures ? ACCENT : withAlpha(ACCENT, 0.35))),
          },
          text: row.values.map(cell),
          textposition: "outside",
          cliponaxis: false,
          hovertemplate: "%{x} allowed: %{text}<extra></extra>",
          name: t.value_label,
        }]
      : [];
    layoutAxes = {
      xaxis: { title: { text: "Allowed failures" }, type: "category" },
      yaxis: { title: { text: sentence(t.value_label) }, rangemode: "tozero" },
    };
  }
  const layout = {
    height: 340,
    showlegend: asLines,
    bargap: 0.45,
    ...layoutAxes,
  };

  const timeEach = result.test_time_per_unit != null
    ? formatWithUnit(result.test_time_per_unit, unit, REQUIRED)
    : isMtbf
    ? null
    : result.test_multiple === 1
    ? "1 mission"
    : `${formatNumber(result.test_multiple, REQUIRED)} missions`;
  const stats = [
    result.units
      ? { label: "Units", value: formatNumber(result.units, { sig: 7 }) }
      : { label: "Total test time", value: formatWithUnit(result.total_test_time, unit, REQUIRED) },
    timeEach && { label: "Time each", value: timeEach },
    isMtbf && result.failure_terminated
      ? { label: "Run to failure number", value: String(result.failures) }
      : { label: "Failures allowed", value: String(result.failures) },
    result.consumer_risk != null && { label: "Pass chance at the target", value: pct(result.consumer_risk) },
  ].filter(Boolean);

  // The risks (and β's warning) are in the note line; the assumptions keep the rest.
  const shapeWarning = result.shape_sensitivity?.warning || null;
  const assumptions = (result.assumptions || []).filter(
    (a) => !/the (consumer|producer)['’]s risk[,)]/.test(a) && a !== shapeWarning);
  const details = [
    !isMtbf && { label: "Reliability shown", value: pct(result.demonstrated_reliability, 2) },
    result.units && result.total_test_time != null && {
      label: "Total test time", value: formatWithUnit(result.total_test_time, unit, REQUIRED),
    },
    isMtbf && { label: "MTBF to show", value: formatWithUnit(result.mtbf, unit) },
  ].filter(Boolean);

  return (
    <>
      <ResultSummary tone={shapeWarning ? "caveat" : "neutral"} stats={stats}>
        {planNote(result, unit)}
        {timeNote && <span className="demo-time-note">{timeNote}</span>}
        {shapeWarning && <span className="demo-shape-warn">{shapeWarning}</span>}
      </ResultSummary>
      {actions && <div className="rs-actions">{actions}</div>}

      <Plot data={traces} layout={layout} download={`Demonstration test — ${String(t.value_label).toLowerCase()} by failures allowed`} />

      <ResultDetails rows={details}>
        <CardHeader level={3} spaced title="Trade-off" />
        <div className="demo-table-wrap mt-4">
          <table className="table table-numbers">
            <thead>
              <tr>
                <th>{t.row_label || t.value_label}</th>
                {t.failures.map((f) => (
                  <th key={f}>{failuresLabel(f)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {t.rows.map((r) => (
                <tr key={r.label} className={r.selected ? "is-selected" : undefined}>
                  <td>{r.label}</td>
                  {r.values.map((v, j) => (
                    <td key={j} className={r.selected && j === planCol ? "strategy-best" : ""}>
                      {cell(v)}
                      {total(v, r.x) && <span className="text-muted xs"> · {total(v, r.x)}</span>}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {t.row_label && (
          <p className="text-muted sm mt-1 mb-0">
            Cells: {t.value_label.charAt(0).toLowerCase() + t.value_label.slice(1)}
            {t.rows.some((r) => total(1, r.x)) ? ", and the test time of them all" : ""}. The highlighted
            cell is this plan.
          </p>
        )}

        {result.at_other_shapes?.length > 0 && (
          <OtherShapes rows={result.at_other_shapes} unit={unit} timeUnit={result.mission_time != null} />
        )}

        <OcCurve result={result} />

        {assumptions.length > 0 && (
          <>
            <CardHeader level={3} spaced title="Assumptions" />
            <ul className="demo-assumptions text-muted">
              {assumptions.map((a) => (
                <li key={a}>{a}</li>
              ))}
            </ul>
          </>
        )}
      </ResultDetails>
    </>
  );
}
