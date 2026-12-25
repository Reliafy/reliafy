import Plot from "./Plot.jsx";
import { fitLine } from "../plotTheme.js";
import { unitInText } from "./unitText.js";
import { formatCount, formatNumber, formatPercentDecimals, formatRange } from "../format.js";
import { intervalWords, levelPct } from "../levels.js";

// As of now with the simulation (#220, #221): the time to the next system
// failure from the blocks' states, its mean (the mean residual life),
// percentiles, the chance it has come by each time, and the blocks whose
// failures most often cause it. Shows only when the result carries it.

const fmtPct = (v) => (v == null || !Number.isFinite(v) ? "—" : formatPercentDecimals(v, { decimals: 1 }));

export function meanResidualLife(nf) {
  if (!nf || nf.mean == null) return null;
  return `${nf.mean_is_lower_bound ? "≥ " : ""}${formatNumber(nf.mean, { sig: 4 })}`;
}

export default function RbdNextFailure({ result, unit }) {
  const nf = result?.next_failure;
  if (!nf) return null;
  const u = unit ? ` ${unitInText(unit)}` : "";
  const pc = nf.percentiles || {};
  const level = nf.confidence || 0.95;
  const curve = nf.curve || {};
  const causes = nf.causes || [];
  return (
    <div className="rbd-next-failure">
      <div className="ds-section-h">
        Next system failure from now
      </div>
      {nf.down_now > 0 && (
        <p className="text-muted m-0">
          The system is down now{nf.down_now < 1 ? ` in ${fmtPct(nf.down_now)} of the histories` : ""}: its next
          failure is counted from now, after it is restored.
        </p>
      )}
      <div className="rbd-avail-metrics">
        <div className="alt-metric" title="The mean time from now to the next system failure: the mean residual life given the blocks' states.">
          <span className="k">Mean residual life</span>
          <span className="v">{meanResidualLife(nf)}{u}</span>
        </div>
        <div className="alt-metric" title={`${levelPct(level)} confidence interval on the mean`}>
          <span className="k">{intervalWords("interval", level)}</span>
          <span className="v">
            {formatRange(nf.mean_lower, nf.mean_upper, (n) => formatNumber(n, { sig: 4 }))}
          </span>
        </div>
        <div className="alt-metric" title="Half of the histories fail by then">
          <span className="k">Median</span>
          <span className="v">{formatNumber(pc.p50, { sig: 4 })}{pc.p50 != null ? u : ""}</span>
        </div>
        <div className="alt-metric" title="10% of the histories fail by then">
          <span className="k">10% fail by</span>
          <span className="v">{formatNumber(pc.p10, { sig: 4 })}{pc.p10 != null ? u : ""}</span>
        </div>
      </div>
      {curve.t?.length > 1 && (
        <Plot
          download="Chance of the next system failure"
          data={[fitLine({
            x: curve.t, y: curve.cdf, name: "P(failed by t)", hovertemplate: "%{x:,.4~g}: %{y:.1%}<extra></extra>",
          })]}
          layout={{
            height: 260,
            showlegend: false,
            xaxis: { title: { text: `Time from now${unit ? ` (${unit})` : ""}` } },
            yaxis: { title: { text: "P(next failure by t)" }, range: [0, 1.02], tickformat: ".0%" },
          }}
        />
      )}
      {causes.length > 0 && (
        <div className="rbd-avail-nodes">
          <div className="ds-section-h">Likely cause</div>
          {causes.map((c) => (
            <div className="rbd-avail-bar" key={c.id}>
              <span className="rbd-avail-bar-label" title={c.label}>{c.label}</span>
              <span className="rbd-avail-bar-track">
                <span className="rbd-avail-bar-fill" style={{ width: `${Math.round((c.share || 0) * 100)}%` }} />
              </span>
              <span className="rbd-avail-bar-pct text-muted sm">{fmtPct(c.share)}</span>
            </div>
          ))}
        </div>
      )}
      <p className="text-muted" style={{ margin: "8px 0 0" }}>
        {formatCount(nf.n_simulations)} simulated histories from the blocks' states now, over {formatNumber(nf.window, { sig: 4 })}
        {u}. Each block's share is how often its failure was the one that took the system down first.
        {nf.mean_is_lower_bound
          ? ` ${fmtPct(1 - nf.failed_share)} of the histories had not failed by the window's end, so the mean is a lower bound.`
          : ""}
      </p>
    </div>
  );
}
