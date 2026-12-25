import { Fragment } from "react";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import { formatNumber, formatPercent, formatWithUnit } from "../format.js";
import { ELEMENTS, availabilityText, rateUnitText, readerNote, usedElements, weightsText } from "../maintainability.js";

// A maintainability prediction's results: the figures first (Mct, M_max,
// availability, MTBF), then where the time goes, the Pareto of the lines, the
// roll-up by assembly, and every line's figures folded under Details.
//
//   result   the server's results (analyse, or a saved prediction's)
//   actions  node — buttons under the answer (Save)
//   shared   in a report or on a shared page: read by somebody else, so only the figures there are, in
//            words, and none of the notes on what its author could add

const pctText = (p) => `${Math.round(p * 1000) / 10}%`;

function Bar({ share, tone = "acc" }) {
  const w = Math.max(0, Math.min(100, Math.round((share || 0) * 1000) / 10));
  return (
    <span className={`mp-bar mp-bar-${tone}`} aria-hidden="true">
      <span className="mp-bar-fill" style={{ width: `${w}%` }} />
    </span>
  );
}

export default function MaintainabilityResult({ result, actions, shared = false }) {
  if (!result) return null;
  const unit = result.unit || "hours";
  const p = pctText(result.percentile ?? 0.95);
  const stats = [
    { label: "Mean repair time (Mct)", value: formatWithUnit(result.mct, unit) },
    result.m_max != null || !shared
      ? { label: shared ? `${p} of repairs done by (M_max)` : `Most repairs done by (M_max, ${p})`, value: result.m_max != null ? formatWithUnit(result.m_max, unit) : "—",
          hint: result.m_max == null ? "Needs a spread on the lines" : null }
      : null,
    result.availability != null || !shared
      ? { label: "Inherent availability", value: availabilityText(result.availability),
          hint: result.availability == null ? "Needs failure rates or an MTBF" : null }
      : null,
    result.mtbf_hours != null
      ? { label: shared ? "Mean time between failures (MTBF)" : "MTBF", value: formatWithUnit(result.mtbf_hours, "hours"),
          hint: result.mtbf_source === "typed" ? "As typed" : "1 ÷ the summed failure rates" }
      : null,
  ];
  // Amber only for what limits the figures shown; a figure that isn't there says why under its dash.
  const partSpread = result.m_max != null && !!result.m_max_note;
  const reader = shared ? readerNote(result) : null;
  const tone = (reader ? reader.caveat : result.weights?.source === "equal" || partSpread) ? "caveat" : "neutral";
  const elementCols = usedElements(result);
  const rateUnit = rateUnitText(result.failure_rate_unit);
  const rated = result.weights?.source !== "equal";
  return (
    <div className="mp-result">
      <ResultSummary tone={tone} stats={stats} wt="mp-result">
        {reader ? reader.text : <>
          {weightsText(result)}
          {result.weights?.source === "equal" && result.weights?.note ? ` ${result.weights.note}` : ""}
          {result.m_max_note ? ` ${result.m_max_note}` : ""}
          {result.availability_note ? ` ${result.availability_note}` : ""}
        </>}
      </ResultSummary>
      {actions && <div className="mp-actions">{actions}</div>}

      {/* With one repair time a line and no elements, this table would be five zeros and a total. */}
      {elementCols.length > 0 && <section className="mp-section">
        <h3>Where the repair time goes</h3>
        <p className="text-muted">Each element's share of the mean repair time, over every line, weighted the same way.</p>
        <ScrollCue className="maint-scroll">
          <table className="table">
            <thead><tr><th>Element</th><th className="num">Time ({unit})</th><th className="num">Share</th><th className="mp-barcol"><span className="sr-only">Share</span></th></tr></thead>
            <tbody>
              {Object.values(result.elements || {}).map((e) => (
                <tr key={e.label}>
                  <td>{e.label}</td>
                  <td className="num">{formatNumber(e.time)}</td>
                  <td className="num">{formatPercent(e.share)}</td>
                  <td className="mp-barcol"><Bar share={e.share} tone="muted" /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollCue>
      </section>}

      <section className="mp-section">
        <h3>What takes the time: the lines, largest share first</h3>
        <p className="text-muted">
          A line's share is its failure rate × quantity × repair time, out of the total.
          {!shared && " Shorten the repair of the lines at the top, or make them fail less often, and the mean repair time comes down most."}
        </p>
        <ScrollCue className="maint-scroll">
          <table className="table">
            <thead>
              <tr>
                <th className="mp-line">Line</th>
                <th className="num mp-wide">Qty</th>
                {rated && <th className="num mp-wide">Failure rate<span className="th-unit">{rateUnit}</span></th>}
                <th className="num">{shared ? "Repair time" : "MTTR"}<span className="th-unit">{unit}</span></th>
                <th className="num">Share</th>
                <th className="num mp-wide">Cumulative</th>
                <th className="mp-barcol"><span className="sr-only">Share</span></th>
              </tr>
            </thead>
            <tbody>
              {(result.pareto || []).map((l) => (
                <tr key={l.index}>
                  <td>
                    <div className="lib-name">{l.name || l.ref}</div>
                    {(l.ref || l.assembly) && <div className="text-muted sm">{[l.ref, l.assembly].filter(Boolean).join(" · ")}</div>}
                    {/* On a phone these two columns are words here, so the times and shares fit beside the name. */}
                    <div className="mp-narrow text-muted sm">Qty {formatNumber(l.quantity)}{rated ? ` · ${formatNumber(l.failure_rate)} ${rateUnit}` : ""}</div>
                  </td>
                  <td className="num mp-wide">{formatNumber(l.quantity)}</td>
                  {rated && <td className="num mp-wide">{formatNumber(l.failure_rate)}</td>}
                  <td className="num">{formatNumber(l.mttr)}</td>
                  <td className="num">{formatPercent(l.share)}</td>
                  <td className="num mp-wide">{formatPercent(l.cumulative)}</td>
                  <td className="mp-barcol"><Bar share={l.share} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollCue>
      </section>

      {result.assemblies?.length > 0 && (
        <section className="mp-section">
          <h3>By assembly</h3>
          <p className="text-muted">Each assembly's lines together: its own mean repair time and its share of the total.</p>
          <ScrollCue className="maint-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>Assembly</th>
                  <th className="num mp-wide">Lines</th>
                  {rated && <th className="num mp-wide">Failure rate<span className="th-unit">{rateUnit}</span></th>}
                  <th className="num">{shared ? "Mean repair time" : "Mct"}<span className="th-unit">{unit}</span></th>
                  <th className="num">Share</th>
                  <th className="mp-barcol"><span className="sr-only">Share</span></th>
                </tr>
              </thead>
              <tbody>
                {result.assemblies.map((a) => (
                  <tr key={a.path}>
                    <td style={{ paddingLeft: `${12 + (a.level - 1) * 18}px` }}>{a.path.split(" › ").pop()}</td>
                    <td className="num mp-wide">{a.lines}</td>
                    {rated && <td className="num mp-wide">{formatNumber(a.failure_rate)}</td>}
                    <td className="num">{formatNumber(a.mct)}</td>
                    <td className="num">{formatPercent(a.share)}</td>
                    <td className="mp-barcol"><Bar share={a.share} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollCue>
        </section>
      )}

      <ResultDetails summary="Every line's figures" rows={[
        { label: "Lines", value: result.counts?.lines },
        { label: "Lines with a failure rate", value: result.counts?.with_rates },
        { label: "Lines with a spread (for M_max)", value: result.counts?.with_spread },
        result.system_failure_rate != null
          ? { label: `System failure rate (${rateUnit})`, value: formatNumber(result.system_failure_rate, { sig: 4 }) }
          : null,
        { label: "Mean repair time (Mct) in hours", value: formatNumber(result.mct_hours, { sig: 4 }) },
      ]}>
        <ScrollCue className="maint-scroll">
          <table className="table">
            <thead>
              <tr>
                <th className="mp-line">Line</th>
                <th className="num">Qty</th>
                {rated && <th className="num">Failure rate</th>}
                {elementCols.map((e) => <th key={e.key} className="num" title={e.label}>{e.short}</th>)}
                <th className="num">MTTR<span className="th-unit">{unit}</span></th>
                <th className="num">Sigma</th>
                <th className="num">M_max<span className="th-unit">{p}</span></th>
              </tr>
            </thead>
            <tbody>
              {(result.lines || []).map((l) => (
                <tr key={l.index}>
                  <td>
                    <div className="lib-name">{l.name || l.ref}</div>
                    {(l.ref || l.assembly) && <div className="text-muted sm">{[l.ref, l.assembly].filter(Boolean).join(" · ")}</div>}
                  </td>
                  <td className="num">{formatNumber(l.quantity)}</td>
                  {rated && (
                    <td className="num">
                      {formatNumber(l.failure_rate)}
                      {l.rate_source === "reliability_prediction" && <span className="text-muted sm" title="From the reliability prediction"> (pred.)</span>}
                    </td>
                  )}
                  {elementCols.map((e) => (
                    <Fragment key={e.key}><td className="num">{l.elements?.[e.key] != null ? formatNumber(l.elements[e.key]) : "—"}</td></Fragment>
                  ))}
                  <td className="num">{formatNumber(l.mttr)}</td>
                  <td className="num">{l.sigma != null ? formatNumber(l.sigma) : "—"}</td>
                  <td className="num">{l.m_max != null ? formatNumber(l.m_max) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollCue>
        <p className="text-muted">
          Mct = Σ(λ·q·MTTR) ÷ Σ(λ·q). M_max: each line's repair time is lognormal with its MTTR as the mean and its
          spread; the system's repair time is the mix of the lines' (weighted by λ·q), and M_max is that mix's {p} point.
          Inherent availability = MTBF ÷ (MTBF + Mct), both in hours.
          {" "}{ELEMENTS.map((e) => e.short).join(", ")}: the elements of a repair, in order.
        </p>
      </ResultDetails>
    </div>
  );
}
