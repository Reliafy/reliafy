import Plot from "../Plot.jsx";
import Chip from "../ui/Chip.jsx";
import { formatNumber } from "../../format.js";
import { bandPair, dataPoints, fitLine, referenceShape } from "../../plotTheme.js";
import { bandLevel, fittedPastAge, medianLowerText, medianText, rankColumn, riskText, riskTone, riskUpperText, sortColumn, sortRiskRows } from "../../joint.js";
import { PlotCard } from "./ModelLayouts.jsx";
import ChartPair from "./ChartPair.jsx";
import ScrollCue from "../ui/ScrollCue.jsx";
import { unitInText } from "../unitText.js";
import "./ModelFrame.css";

// Risk now, one implementation for every place it shows: the table of running
// units (chance of failing over each horizon, median life left, highest risk
// first), a chosen unit in words, and its two charts. The condition and life
// model's own page shows the units in its data (JointResultView); the
// Explorer's class fleet shows the positions under an item class (ClassFleet),
// each scored with the model linked to it.

const n3 = (v) => formatNumber(v);

// The band is two-sided at the curve's own level (``alpha_ci``); a curve saved without one takes
// ``alpha`` (the model's: 1 - its ``confidence``), else 90%.
export function SurvivalChart({ curve, unit, name, title, age = null, fill = false, alpha = 0.1 }) {
  if (!curve?.x) return null;
  const traces = [];
  if (curve.sf_lower && curve.sf_upper) {
    traces.push(...bandPair(curve.x, curve.sf_lower, curve.sf_upper,
                            { name: `${bandLevel(curve.alpha_ci ?? alpha, 0.1)} band (two-sided)` }));
  }
  traces.push(fitLine({ x: curve.x, y: curve.sf, name: "Survival" }));
  const layout = {
    height: 320,
    xaxis: { title: { text: `Age since new${unit ? ` (${unitInText(unit)})` : ""}` } },
    yaxis: { title: { text: "Probability still running" }, range: [0, 1.02] },
    shapes: age != null ? [referenceShape({ x: age })] : [],
    showlegend: true,
  };
  return <Plot fill={fill} data={traces} layout={layout} download={`${name || "Model"} — ${title}`} />;
}

export function MarkerChart({ pred, results, name, fill = false }) {
  const m = pred.marker || {};
  const unit = results.unit || "";
  const marker = results.marker || "reading";
  const pts = pred.markers || [];
  const traces = [
    ...bandPair(m.x, m.lower, m.upper, { name: `${bandLevel(pred.alpha_ci, 0.1)} interval of its path (two-sided)` }),
    fitLine({ x: m.x, y: m.mean, name: "Its path (smoothed, then projected)" }),
    dataPoints({ x: pts.map((p) => p[0]), y: pts.map((p) => p[1]), name: "Its readings" }),
  ];
  const layout = {
    height: 320,
    xaxis: { title: { text: `Age since new${unit ? ` (${unitInText(unit)})` : ""}` } },
    yaxis: { title: { text: `${marker}${results.marker_unit ? ` (${results.marker_unit})` : ""}` } },
    shapes: [referenceShape({ x: pred.age })],
    showlegend: true,
  };
  return <Plot fill={fill} data={traces} layout={layout} download={`${name || "Model"} — reading trajectory`} />;
}

// Each chance, with its 90% one-sided upper bound under it where the row has one.
function RiskCells({ row, cols }) {
  return cols.map((i) => {
    const up = riskUpperText(row.risk_upper?.[i]);
    return (
      <td key={i} className="num">
        <Chip tone={riskTone(row.risk?.[i])}>{riskText(row.risk?.[i])}</Chip>
        {up && <span className="joint-risk-up text-muted xs" title="90% upper bound: at most this">{up}</span>}
      </td>
    );
  });
}

export { rankColumn, sortColumn };

// The rows a risk table shows, highest risk first over the column ``col``
// (left out, the one rankColumn picks); rows with no risk keep their order,
// after the rest. ``first``: the id of a row that leads whatever its risk (the
// Explorer's node's own position, above the ones below it).
export function riskOrder(rows, labels, col = null, first = null) {
  const all = rows || [];
  const lead = first == null ? [] : all.filter((r) => r.id === first);
  const rest = first == null ? all : all.filter((r) => r.id !== first);
  const scored = rest.filter((r) => r.risk);
  return [...lead, ...sortRiskRows(scored, col ?? rankColumn(scored, labels)), ...rest.filter((r) => !r.risk)];
}

// The table. `rows`: [{id, risk: [..], median_remaining, median_reached}] (a
// row with no `risk` has none to show: a dash in each cell, or `whyNot(row)`
// in words across them). `lead`: the columns before the risk ([{id, label,
// num, cell(row)}]); `unit`: the time unit the median life left is in. `first`: a
// row's id that leads the table (riskOrder). `only`: show this one horizon's column (a phone, where
// the ranked one would otherwise be off the side).
export function RiskTable({
  rows: given, labels = [], unit = "", lead, selected, onPick, live = true, whyNot = null,
  empty = "No units are still running in the data.", sortCol = null, first = null, only = null,
}) {
  const rows = riskOrder(given, labels, sortCol, first);
  if (!rows.length) return <p className="text-muted sm mf-pad">{empty}</p>;
  const cols = labels.map((_, i) => i).filter((i) => only == null || i === only);
  const columns = lead || [
    { id: "unit", label: "Unit", cell: (r) => r.id },
    { id: "age", label: `Age${unit ? ` (${unitInText(unit)})` : ""}`, num: true, cell: (r) => n3(r.age) },
  ];
  return (
    <table className="table">
      <thead>
        <tr>
          {columns.map((c) => <th key={c.id} className={`col-${c.id}${c.num ? " num" : ""}`}>{c.label}</th>)}
          {cols.map((i) => <th key={i} className="num joint-risk-h">Fails in next {labels[i]}</th>)}
          <th className="num joint-life-h">Median life left{unit ? ` (${unitInText(unit)})` : ""}</th>
          <th><span className="sr-only">View</span></th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => {
          const why = !r.risk && whyNot ? whyNot(r) : null;
          const pick = r.risk ? () => onPick(r.id) : undefined;
          return (
            <tr key={r.id} className={"risk-row" + (r.risk ? " is-clickable" : "") + (selected === r.id ? " is-selected" : "")} onClick={pick}>
              {columns.map((c) => <td key={c.id} className={`col-${c.id}${c.num ? " num" : ""}`}>{c.cell(r)}</td>)}
              {r.risk ? (
                <>
                  <RiskCells row={r} cols={cols} />
                  <td className="num">
                    {medianText({ ...r, life_level: null })}
                    {medianLowerText(r) && (
                      <span className="joint-risk-up text-muted xs" title="90% lower bound: at least this">{medianLowerText(r)}</span>
                    )}
                  </td>
                </>
              ) : why ? (
                <td colSpan={cols.length + 1} className="joint-risk-why text-muted sm">{why}</td>
              ) : (
                <>
                  {cols.map((i) => <td key={i} className="num">—</td>)}
                  <td className="num">—</td>
                </>
              )}
              <td>
                {r.risk && (
                  <button type="button" className="link screen-only" aria-pressed={selected === r.id}
                          onClick={(e) => { e.stopPropagation(); onPick(r.id); }}>
                    {selected === r.id && live ? "Shown" : "View"}
                  </button>
                )}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

// A unit's prediction: who it is, its chance of failing over each stretch, and its median life left.
// `what`: what it's called here ("Unit", or the Explorer's "Position").
export function UnitSummary({ view, results, what = "Unit" }) {
  const unit = results.unit || "";
  const labels = view.horizons?.labels || results.horizons?.labels || [];
  const bounds = labels.some((_, i) => view.risk_upper?.[i] != null);
  return (
    <div className="joint-unit-sum" role="status">
      <p className="m-0">
        {view.unit_id ? <>{what} <b>{view.unit_id}</b>, </> : "This unit, "}
        age {n3(view.age)}{unit ? ` ${unit.toLowerCase()}` : ""}, {view.markers.length} reading{view.markers.length === 1 ? "" : "s"}.{" "}
        Median life left: {medianText(view, unit)}.
      </p>
      {/* A unit entered at an earlier age than the data runs to: right for a younger unit, hindsight for a look back. */}
      {fittedPastAge(view) && <p className="text-muted sm m-0">{fittedPastAge(view, unit)}</p>}
      <ScrollCue label="Chance of failing">
        <table className="table table-numbers table-compact">
          <thead>
            <tr>
              <th>Fails in the next</th>
              <th className="num">Chance</th>
              {bounds && <th className="num">At most (90%)</th>}
            </tr>
          </thead>
          <tbody>
            {labels.map((l, i) => (
              <tr key={l}>
                <td>{l}</td>
                <td className="num"><Chip tone={riskTone(view.risk?.[i])}>{riskText(view.risk?.[i])}</Chip></td>
                {bounds && <td className="num">{view.risk_upper?.[i] != null ? riskText(view.risk_upper[i]) : "—"}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollCue>
    </div>
  );
}

// Its two charts, read together (its survival from now follows from where
// its reading is heading): side by side where each is wide enough to read,
// else one under the other, or one at a time (`together` false: beside a ranking) (ChartPair).
export function UnitCharts({ view, results, name, together = true }) {
  const unit = results.unit || "";
  return (
    <ChartPair
      together={together}
      items={[
        { id: "survival", label: "Survival from now", node: (
          <PlotCard title="Survival from now">
            <SurvivalChart fill curve={view.prediction} unit={unit} name={name} title="unit survival" age={view.age} />
          </PlotCard>
        ) },
        { id: "reading", label: `Its ${results.marker || "reading"}`, node: (
          <PlotCard title={`Its ${results.marker || "reading"}`}>
            <MarkerChart fill pred={view.prediction} results={results} name={name} />
          </PlotCard>
        ) },
      ]}
    />
  );
}
