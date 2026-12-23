import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { compareRbdRuns } from "../api.js";
import PageHeader from "../components/ui/PageHeader.jsx";
import ResultSummary from "../components/ui/ResultSummary.jsx";
import Chip from "../components/ui/Chip.jsx";
import Plot from "../components/Plot.jsx";
import { COLORWAY, bandPair, fitLine, withAlpha, lineDash } from "../plotTheme.js";
import { rollingMean } from "../components/RbdCalculator.jsx";
import { unitInText } from "../components/unitText.js";
import { formatCount, formatNumber } from "../format.js";
import { formatDateTime } from "../dates.js";
import { availabilityText, compareSummary, runsPath, runtimeText } from "../rbdRuns.js";
import { availabilityPct } from "../components/availabilityPrecision.js";
import "../components/RbdRuns.css";
import { RBDS_PATH, SYSTEM_MODELS_LABEL } from "../navigation.js";
import { RowLink, rowOpen } from "../components/LibRows.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import Loading from "../components/ui/Loading.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";

import Card from "../components/ui/Card.jsx";
const when = (iso) =>
  iso ? formatDateTime(iso, { year: false }) : "—";

const tint = withAlpha;

// Several runs' A(t), each with its band, on one chart (#112): the same
// diagram run again, over another window, or after a change.
function OverlayChart({ runs, unit }) {
  const traces = [];
  let lo = 1;
  let hi = 0;
  runs.forEach((r, i) => {
    const c = r.curve;
    if (!(c?.t?.length > 1)) return;
    const color = COLORWAY[i % COLORWAY.length];
    const mid = rollingMean(c.t, c.availability).y;
    const band = c.lower?.length === c.t.length && c.upper?.length === c.t.length;
    const lower = band ? rollingMean(c.t, c.lower).y : null;
    const upper = band ? rollingMean(c.t, c.upper).y : null;
    // Scaled to the curves: a short run's band can span far more than the
    // differences between runs, and would flatten them.
    for (const v of mid) {
      if (v != null && Number.isFinite(v)) {
        lo = Math.min(lo, v);
        hi = Math.max(hi, v);
      }
    }
    if (band) traces.push(...bandPair(c.t, lower, upper, { fillcolor: tint(color, 0.1) }));
    traces.push(fitLine({
      x: c.t, y: mid, name: `Run ${i + 1}`, line: { color, dash: lineDash(i) },
      hovertemplate: `Run ${i + 1}<br>t = %{x:,.4~g}${unit ? ` ${unitInText(unit)}` : ""}<br>A(t) = %{y:.5f}<extra></extra>`,
    }));
  });
  if (!traces.length) return null;
  const pad = Math.max((hi - lo) * 0.25, 1e-5);
  return (
    <Plot
      download="Availability of each run"
      data={traces}
      layout={{
        height: 320,
        xaxis: { title: { text: unit ? `Time (${unit}) · each run's A(t), smoothed` : "Time" } },
        yaxis: { title: { text: "Availability" }, tickformat: ".4~%", range: [Math.max(0, lo - pad), Math.min(1, hi) + pad] },
        showlegend: false,
      }}
    />
  );
}

// Compare simulation runs (#112): the answer, then the runs' curves overlaid,
// then a row per run (its colour is its line's).
export default function RbdRunsCompare() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const ids = (params.get("ids") || "").split(",").filter(Boolean);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const key = ids.join(",");
  const tooFew = ids.length < 2;

  useEffect(() => {
    setData(null);
    setError(null);
    if (ids.length < 2) return;
    compareRbdRuns(ids).then(setData).catch((err) => setError(err.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const runs = data?.runs || [];
  const sum = compareSummary(runs);
  const names = [...new Set(runs.map((r) => r.rbd_name).filter(Boolean))];
  const unit = runs[0]?.unit || "";
  const u = unit ? ` ${unitInText(unit)}` : "";
  const rbdId = runs.length && runs.every((r) => r.rbd_id === runs[0].rbd_id) ? runs[0].rbd_id : null;

  return (
    <div className="app rbd-runs">
      <PageHeader
        crumbs={[{ label: SYSTEM_MODELS_LABEL, to: RBDS_PATH }, { label: "Simulation runs", to: runsPath(rbdId) }]}
        title="Compare runs"
        meta={names.length ? names.join(" · ") : null}
      />
      {/* Opened with fewer than two runs (a bookmark, the back button, a
          shared link): nothing to compare yet, not an error. */}
      {tooFew && (
        <EmptyState level={2} title="Nothing to compare yet"
                    body="Pick two or more finished runs on Simulation runs to compare them."
                    action={<Link to={runsPath()}>Open Simulation runs</Link>} />
      )}
      {error && <LoadFailed what="Couldn't compare the runs." error={error} />}
      {!data && !error && !tooFew && <Loading card />}
      {data && (
        <Card>
          {sum ? (
            <ResultSummary
              stats={[
                { label: "Runs", value: String(sum.count) },
                { label: "Lowest availability over the window", value: sum.low },
                { label: "Highest availability over the window", value: sum.high },
                sum.overlap != null && { label: "Intervals overlap", value: sum.overlap ? "All" : "Not all" },
              ]}
            >
              {data.missing?.length ? `${data.missing.length} run${data.missing.length === 1 ? " isn't" : "s aren't"} shown: not finished, or no longer kept.` : null}
            </ResultSummary>
          ) : (
            <p className="rbd-runs-note text-muted sm">These runs have no simulated figures to compare.</p>
          )}
          <OverlayChart runs={runs} unit={unit} />
          <div className="lib">
            <table className="table">
              <thead>
                <tr>
                  <th>Run</th>
                  <th>Availability over the window</th>
                  <th className="lib-opt">Long run</th>
                  <th className="lib-opt">Window</th>
                  <th className="lib-opt">Replications</th>
                  <th className="lib-opt">Runtime</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((r, i) => {
                  const a = availabilityText(r.availability);
                  const long = r.simulated_long_run;
                  const ss = r.steady_state_availability ?? (long?.settled ? long.availability : null);
                  return (
                    <tr key={r.run_id} className="is-clickable" onClick={rowOpen(navigate, `/systems/runs/${r.run_id}`)}>
                      <td>
                        <RowLink to={`/systems/runs/${r.run_id}`}><Chip dot={COLORWAY[i % COLORWAY.length]}>Run {i + 1}</Chip></RowLink>{" "}
                        <span className="text-muted sm">{when(r.created_at)}</span>
                      </td>
                      <td className="lib-n">
                        {a.value}
                        {a.interval && <span className="rbd-runs-ci text-muted sm"> {a.interval}</span>}
                      </td>
                      <td className="lib-opt lib-n">{ss != null ? availabilityPct(ss) : "—"}{long?.settled && <span className="text-muted sm"> simulated</span>}</td>
                      <td className="lib-opt lib-n">{r.window != null ? `${formatNumber(r.window)}${u}` : "—"}</td>
                      <td className="lib-opt lib-n">{formatCount(r.replications)}</td>
                      <td className="lib-opt lib-n">{runtimeText(r.runtime_s)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
