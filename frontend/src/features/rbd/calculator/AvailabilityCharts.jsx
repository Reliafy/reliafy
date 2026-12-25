// The charts of a repairable diagram's availability answer: availability over time (exact and
// simulated, with a rolling mean) and each block's share of downtime as bars.
import Plot from "../../../components/Plot.jsx";
import { DATA_INK, MUTED, bandPair, fitLine, legendBg, referenceShape } from "../../../plotTheme.js";
import RbdPfdChart from "../../../components/RbdPfdChart.jsx";
import { unitInText } from "../../../components/unitText.js";
import { formatNumber, formatPercentDecimals } from "../../../format.js";
import { pctOf } from "./availabilityText.js";

export function DowntimeBars({ rows, title, note }) {
  if (!rows?.length) return null;
  return (
    <div className="rbd-avail-nodes">
      <div className="ds-section-h">{title}</div>
      {rows.map((n) => (
        <div className="rbd-avail-bar" key={n.id}>
          <span className="rbd-avail-bar-label" title={n.label}>{n.label}</span>
          <span className="rbd-avail-bar-track">
            <span className="rbd-avail-bar-fill" style={{ width: `${Math.round((n.share || 0) * 100)}%` }} />
          </span>
          <span className="rbd-avail-bar-pct text-muted sm">{formatPercentDecimals(n.share || 0, { decimals: 1 })}</span>
        </div>
      ))}
      {note && <p className="text-muted m-0">{note}</p>}
    </div>
  );
}

// A y-range fitted to the curves given (#308): from zero, availability reads
// as a flat line at the top.
function availabilityRange(...curves) {
  const v = curves.flat().filter((y) => y != null && Number.isFinite(y));
  if (!v.length) return undefined;
  const lo = Math.min(...v);
  const hi = Math.max(...v);
  const pad = Math.max((hi - lo) * 0.12, 1e-5);
  return [Math.max(0, lo - pad), Math.min(1, hi) + pad];
}

// A simulated A(t) as drawn: a centred rolling mean over 5% of its
// horizon. A few hundred replications move A(t) in steps of a fraction of a
// percent, which read as noise; the mean over a short window is the curve.
// ``span`` is the window's length (null when the curve is too short to smooth).
const SMOOTH_FRAC = 0.05;
export function rollingMean(t, y, frac = SMOOTH_FRAC) {
  const n = t?.length || 0;
  if (n < 5 || y?.length !== n) return { y, span: null };
  const span = (t[n - 1] - t[0]) * frac;
  const half = span / 2;
  const out = new Array(n);
  let lo = 0;
  let hi = 0;
  let sum = 0;
  let cnt = 0;
  for (let i = 0; i < n; i++) {
    for (; hi < n && t[hi] <= t[i] + half; hi++) {
      if (y[hi] != null) { sum += y[hi]; cnt += 1; }
    }
    for (; t[lo] < t[i] - half; lo++) {
      if (y[lo] != null) { sum -= y[lo]; cnt -= 1; }
    }
    out[i] = cnt ? sum / cnt : null;
  }
  return { y: out, span };
}

// "smoothed over ≈ 260 hours"
function smoothedText(span, unit) {
  return span ? `smoothed over ≈ ${formatNumber(span, { sig: 2 })}${unit ? ` ${unitInText(unit)}` : ""}` : "";
}

// One chart (#311, #313): the exact A(t) with any simulation over the same
// window drawn on it — or, for a safety function, PFD(t) (RbdPfdChart).
export function AvailabilityChart({ exact, steady, unit, sim = null, safety = null }) {
  const u = unit ? ` ${unitInText(unit)}` : "";
  const c = exact?.curve || {};
  if (!(c.t?.length > 1)) return null;
  const fromNow = exact.from === "now";
  const xTitle = unit ? `Time ${fromNow ? "from now" : "from new"} (${unit})` : "Time";
  // PFD(t) from the library's unavailability, on a log axis with the SIL bands (#322).
  if (safety) return <RbdPfdChart exact={exact} safety={safety} unit={unit} />;
  // The simulation over the same window, smoothed; the exact line as it is.
  const simY = sim ? rollingMean(sim.curve.t, sim.curve.availability) : null;
  const traces = [
    ...(sim
      ? [{
          x: sim.curve.t, y: simY.y, mode: "lines", type: "scatter",
          line: { color: DATA_INK, width: 1 },
          name: `Simulated, ${smoothedText(simY.span, unit) || "as run"}`,
          hovertemplate: `t = %{x:,.4~g}${u}<br>Simulated A(t), smoothed = %{y:.5f}<extra></extra>`,
        }]
      : []),
    fitLine({
      x: c.t, y: c.availability, name: sim ? "Exact" : "A(t)",
      hovertemplate: `t = %{x:,.4~g}${u}<br>A(t) = %{y:.5f}<extra></extra>`,
    }),
  ];
  const shapes = steady != null ? [referenceShape({ y: steady })] : [];
  // The dashed line says what it is, at its right end, on the chart's own background: a simulated curve
  // runs through it.
  const annotations = steady != null
    ? [{ xref: "paper", x: 1, y: steady, xanchor: "right", yanchor: "bottom", showarrow: false,
         text: `Long run ${pctOf(steady)}`, font: { size: 12, color: MUTED }, bgcolor: legendBg(0.9) }]
    : [];
  const plot = (
    <Plot
      download="Availability over time"
      data={traces}
      layout={{
        height: sim ? 320 : 280,
        xaxis: { title: { text: xTitle } },
        // Auto-scaled: availability moves in the third decimal place.
        yaxis: {
          title: { text: "Availability A(t)" }, tickformat: ".4~%",
          range: availabilityRange(c.availability, simY ? simY.y : [], steady != null ? [steady] : []),
        },
        shapes, annotations, showlegend: !!sim,
      }}
    />
  );
  return (
    <div>
      <div className="ds-section-h">Availability over time</div>
      {plot}
      {exact.planned_dips && (
        <p className="text-muted sm m-0">
          The short dips are planned work. Blocks due at the same time are out together.
        </p>
      )}
    </div>
  );
}

// The simulated A(t) (with its band) when there's no exact curve to draw it
// on: the curve and the band smoothed alike, and the axis says over how long.
export function SimulatedChart({ curve, unit }) {
  if (!(curve?.t?.length > 1)) return null;
  const hasBand = curve.lower?.length === curve.t.length && curve.upper?.length === curve.t.length;
  const mid = rollingMean(curve.t, curve.availability);
  const lower = hasBand ? rollingMean(curve.t, curve.lower).y : null;
  const upper = hasBand ? rollingMean(curve.t, curve.upper).y : null;
  const how = smoothedText(mid.span, unit);
  const u = unit ? ` ${unitInText(unit)}` : "";
  const plot = (
    <Plot
      download="Simulated availability over time"
      data={[
        ...(hasBand ? bandPair(curve.t, lower, upper) : []),
        fitLine({
          x: curve.t, y: mid.y, name: "Simulated",
          hovertemplate: `t = %{x:,.4~g}${u}<br>Simulated A(t)${how ? ", smoothed" : ""} = %{y:.5f}<extra></extra>`,
        }),
      ]}
      layout={{
        height: 300,
        xaxis: { title: { text: `${unit ? `Time (${unit})` : "Time"}${how ? ` · simulated A(t), ${how}` : ""}` } },
        // Auto-scaled, not from zero: availability moves in the third decimal
        // place. The (smoothed) band sets the scale too, so what's left of the
        // simulation's noise reads against its uncertainty.
        yaxis: { title: { text: "Availability" }, tickformat: ".4~%", range: availabilityRange(mid.y, lower || [], upper || []) },
        showlegend: false,
      }}
    />
  );
  return <div><div className="ds-section-h">Simulated availability over time</div>{plot}</div>;
}
