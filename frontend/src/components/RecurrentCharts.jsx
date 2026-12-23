import Plot from "./Plot.jsx";
import Panel from "./Panel.jsx";
import { COLORWAY, DATA_INK, NEUTRAL_BAND_FILL, band, dataLine, dataPoints, fitLine, legendBg, withAlpha, lineDash } from "../plotTheme.js";
import { formatBound, formatNumber } from "../format.js";
import { ciText, familyOf, ratioText } from "../recurrentResults.js";
import { ForestChart } from "./model/Effects.jsx";
import { PlotCard, PlotPanel, ScrollCard, TablePanel } from "./model/ModelLayouts.jsx";
import { ciLevelOf, ciPct } from "../levels.js";
import { csvFileName } from "../csv.js";
import { causesCsvRows, mcfCsvRows, nextFailureCsvRows } from "../recurrentCsv.js";

// The charts of a repairable model's tabs, each filling its box in the model
// frame (components/model/): the mean cumulative function (all failures, or
// by cause), the covariates' effects and each system's next failure.

// Inside the plot, top left: a mean cumulative function rises from bottom
// left to top right, so that corner is empty.
const LEGEND_IN = {
  orientation: "v", x: 0.015, xanchor: "left", y: 0.985, yanchor: "top", bgcolor: legendBg(),
};
const MARGIN = { t: 8, r: 12, b: 44 };

export const xTitle = (unit) => (unit ? `Time (${String(unit).toLowerCase()})` : "Time");

function bandTrace(obs, extra = {}) {
  return band({
    x: [...obs.x, ...[...obs.x].reverse()],
    y: [...obs.upper, ...[...obs.lower].reverse()],
    fillcolor: NEUTRAL_BAND_FILL,
    name: "Band",
    ...extra,
  });
}

// The MCF: the observed step with its band (90%), and the fitted model's
// curve (one per level of a covariate model's first text covariate).
export function McfPlot({ r, name }) {
  const obs = r.mcf?.observed || {};
  const fit = r.mcf?.fitted || {};
  const groups = r.mcf?.groups || [];
  const fam = familyOf(r);
  const traces = [];
  // One system has no spread between systems to draw a band from (its bounds sit on the step).
  if (r.n_systems !== 1 && obs.lower?.length && obs.upper?.length) traces.push(bandTrace(obs, { name: `${ciPct(r)} band` }));
  if (obs.x?.length) {
    traces.push(dataPoints({
      x: obs.x, y: obs.mcf, mode: "lines+markers",
      line: { color: DATA_INK, width: 1.25, shape: "hv" },
      marker: { size: 5, line: { width: 0 } }, name: "Failures so far (per system)",
    }));
  }
  if (fam === "regression" && groups.length) {
    groups.forEach((g, k) => traces.push(fitLine({ x: g.x, y: g.mcf, name: g.label, line: { color: COLORWAY[k % COLORWAY.length], dash: lineDash(k) } })));
  } else if (fit.x) {
    const label = fit.simulated ? `${r.model?.name || "Fitted"} (simulated)` : r.model?.name || "Fitted";
    traces.push(fitLine({ x: fit.x, y: fit.mcf, name: label }));
  }
  const layout = {
    margin: MARGIN,
    legend: LEGEND_IN,
    xaxis: { title: { text: xTitle(r.unit) }, rangemode: "tozero" },
    yaxis: { title: { text: "Cumulative failures per system (MCF)" }, rangemode: "tozero" },
  };
  const title = name || r.model?.name || "Repairable model";
  return <Plot fill data={traces} layout={layout} download={`${title} — MCF`}
               csv={{ rows: () => mcfCsvRows(r), filename: csvFileName(title, "MCF") }} />;
}

const hexA = withAlpha;

// Failures by cause: each cause's MCF, and the band of the one chosen (the
// first when none is).
export function CausesPlot({ r, name, chosen }) {
  const causes = r.by_cause?.causes || [];
  const pick = causes.some((c) => c.label === chosen) ? chosen : causes[0]?.label;
  const traces = [];
  causes.forEach((c, k) => {
    const color = COLORWAY[k % COLORWAY.length];
    if (c.label === pick && c.mcf.lower?.length && c.mcf.upper?.length) {
      traces.push(bandTrace(c.mcf, { name: `${c.label}: ${ciPct(r)} band`, fillcolor: hexA(color, 0.12) }));
    }
    traces.push(dataLine({
      x: c.mcf.x, y: c.mcf.mcf, name: c.label,
      line: { color, width: c.label === pick ? 2.25 : 1.5, shape: "hv", dash: lineDash(k) },
    }));
  });
  const layout = {
    margin: MARGIN,
    legend: LEGEND_IN,
    xaxis: { title: { text: xTitle(r.unit) }, rangemode: "tozero" },
    yaxis: { title: { text: "Cumulative failures per system" }, rangemode: "tozero" },
  };
  return <Plot fill data={traces} layout={layout} download={`${name || "Repairable model"} — MCF by cause`}
               csv={{ rows: () => causesCsvRows(r), filename: csvFileName(name || "Repairable model", "MCF by cause") }} />;
}

// The Effects tab (covariate models): each covariate's rate ratio with its 90%
// interval (a reference line at 1), each one as a labelled figure, and the baseline beside them.
export function RecurrentEffects({ r, name }) {
  const coefs = r.coefficients || [];
  const rows = coefs.filter((c) => c.ratio != null).map((c) => ({
    name: c.name.replace(": ", " "), ratio: c.ratio, lo: c.ratio_ci?.[0] ?? null, hi: c.ratio_ci?.[1] ?? null,
    level: ciPct(r),
  }));
  const cats = (r.covariates || []).filter((m) => m.kind === "category");
  const shape = (r.params || []).find((p) => p.name === (r.baseline?.id === "duane" ? "alpha" : "beta"));
  return (
    <PlotPanel
      sideClassName="rec-side"
      plot={
        <PlotCard title={`How many times as often failures come, for each covariate, with its ${ciPct(r)} interval`}>
          <ForestChart rows={rows} ratioLabel="failure rate ratio" name={name} download={`${name || "Repairable model"} — covariate effects`} />
        </PlotCard>
      }
      below={
        <ScrollCard title="Each effect" className="mf-effects-card">
          <ul className="mf-effects-words">
            {coefs.map((c) => (
              <li key={c.name} className="rec-effect-line">
                <span>
                  {c.name.replace(": ", " ")}: failure rate ratio{" "}
                  {c.ratio != null
                    ? formatBound(ratioText(c.ratio).replace(/^×/, ""), { lower: c.ratio_ci?.[0], upper: c.ratio_ci?.[1] },
                      { level: ciLevelOf(r), form: "sentence", fmt: (v) => formatNumber(v, { sig: 3 }) })
                    : "not estimable from these data"}
                </span>
              </li>
            ))}
          </ul>
        </ScrollCard>
      }
      side={
        <>
          <Panel mode="inline" compact title="Baseline"
                 facts={[
                   { key: "model", label: "Model", value: r.baseline?.name || "Crow-AMSAA" },
                   shape && {
                     key: "shape", label: `Shape ${r.baseline?.id === "duane" ? "α" : "β"}`,
                     value: formatNumber(shape.value, { sig: 3 }),
                     bound: ciText(shape.ci) ? `${ciText(shape.ci)} · ${ciPct(r)} two-sided` : null,
                   },
                   ...cats.map((m) => ({ key: `cat-${m.column}`, label: `${m.column} compared with`, value: m.reference })),
                 ]} />
          <p className="life-method text-muted xs">
            A text covariate is compared with the level most systems have. Every coefficient is in the Data tab.
          </p>
        </>
      }
    />
  );
}

// Imperfect repair: each system's chance of running a further time without a
// failure, from where its history leaves it, soonest first.
export function NextFailureView({ r, name }) {
  const nf = r.next_failure || {};
  const unit = String(r.unit || "").trim().toLowerCase();
  const traces = (nf.curves || []).map((c, k) => fitLine({
    x: nf.x, y: c.sf, name: c.system, line: { color: COLORWAY[k % COLORWAY.length], width: 1.75, dash: lineDash(k) },
  }));
  const layout = {
    margin: MARGIN,
    legend: { ...LEGEND_IN, x: 0.985, xanchor: "right" },
    xaxis: { title: { text: `Time from now${unit ? ` (${unit})` : ""}` }, rangemode: "tozero" },
    yaxis: { title: { text: "Chance of no failure yet" }, range: [0, 1.02], tickformat: ".0%" },
  };
  return (
    <TablePanel
      className="rec-next"
      main={
        <PlotCard title="Each system's chance of running on without a failure">
          <Plot fill data={traces} layout={layout} download={`${name || "Repairable model"} — next failure`}
                csv={{ rows: () => nextFailureCsvRows(r), filename: csvFileName(name || "Repairable model", "next failure") }} />
        </PlotCard>
      }
      side={
        <>
          <ScrollCard title="Next failure" sub={unit ? `${unit} from now, soonest first` : "soonest first"}>
            <table className="table table-compact table-numbers">
              <thead><tr><th>System</th><th>Failures</th><th>Median</th><th>10% by</th></tr></thead>
              <tbody>
                {(nf.units || []).map((u) => (
                  <tr key={u.system} title={`${u.system}: age ${formatNumber(u.age)}, ${formatNumber(u.since_failure)} since its last failure${u.virtual_age != null ? `, virtual age ${formatNumber(u.virtual_age)}` : ""}.`}>
                    <td>{u.system}</td>
                    <td>{u.failures}</td>
                    <td>{u.median != null ? formatNumber(u.median, { sig: 3 }) : "—"}</td>
                    <td>{u.b10 != null ? formatNumber(u.b10, { sig: 3 }) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollCard>
          <p className="life-method text-muted xs mf-flex-none">
            Median: half the chance of a failure by then. 10% by: a 1-in-10 chance of a failure by then. {nf.note}
          </p>
        </>
      }
    />
  );
}
