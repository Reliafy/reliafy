import { runLabel } from "./ToolPage.jsx";
import { LEVEL_TEXT } from "../levels.js";
import { useEffect, useRef, useState } from "react";
import { positiveAsk } from "../urlAsks.js";
import Plot from "./Plot.jsx";
import { fitLine, optimumMarker, referenceShape } from "../plotTheme.js";
import { recurrentOverhaul } from "../api.js";
import { unitInText } from "./unitText.js";
import { PlotCard, PlotPanel } from "./model/ModelLayouts.jsx";
import Panel from "./Panel.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import { formatDecimals, formatNumber, formatWithUnit } from "../format.js";
import { costLabel, formatCost, workspaceCurrency } from "../money.js";
import { beyondDataWords } from "../recurrentResults.js";
import Callout from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import useShowAnswer from "../useShowAnswer.js";

// Optimal overhaul interval for a saved recurrent model: minimal repair between
// overhauls, an overhaul renews the system. Minimises the long-run cost rate
// (cr·Λ(T) + co) / T server-side (RePyability's Repairable). Styled like the
// Strategy › Optimal replacement tool: the answer first (#311), the cost-rate
// curve, the cost rates under Details. Laid out for the model frame's Plan
// ahead tab: the curve fills the tab, the costs and the answer beside it.
export default function RecurrentOverhaul({ modelId, unit: rawUnit, name = null }) {
  const unit = rawUnit ? String(rawUnit).toLowerCase() : rawUnit;
  // ?repair=<cost>&overhaul=<cost> (urlAsks.js): the costs filled in and worked out as the tab opens.
  const [cr, setCr] = useState(() => positiveAsk("repair") || "");
  const [co, setCo] = useState(() => positiveAsk("overhaul") || "");
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const u = unit ? ` (${unit})` : "";
  const ut = unit ? unitInText(unit) : "";

  const canRun = Number(cr) > 0 && Number(co) > 0;
  const run = async () => {
    setLoading(true);
    setError(null);
    try {
      setResult(await recurrentOverhaul(modelId, Number(cr), Number(co)));
    } catch (err) {
      setError(err.message);
      setResult(null);
    } finally {
      setLoading(false);
    }
  };

  const asked = useRef(!!(positiveAsk("repair") && positiveAsk("overhaul")));
  useEffect(() => {
    if (!asked.current || !modelId) return;
    asked.current = false;
    run();
  }, [modelId]); // eslint-disable-line react-hooks/exhaustive-deps

  const opt = result?.optimal;
  const answerRef = useShowAnswer(result);
  const beyond = result?.beyond_data;
  const none = result?.never_overhaul;
  let plot = null;
  if (opt && result.curve) {
    const c = result.curve;
    const traces = [
      fitLine({ x: c.t, y: c.cost_rate, name: "Cost rate", connectgaps: false }),
      optimumMarker({ x: [opt.interval], y: [opt.cost_rate], name: "Optimum T*", text: [`T* ${formatNumber(opt.interval)}`] }),
    ];
    const layout = {
      xaxis: { title: { text: `Overhaul or replacement interval${u}` } },
      yaxis: { title: { text: `Long-run cost (${workspaceCurrency()}) per ${ut ? ut.replace(/s$/, "") : "unit of time"}` }, rangemode: "tozero", range: [0, opt.cost_rate * 2.5] },
      shapes: [referenceShape({ x: opt.interval, line: { dash: "dot" } })],
    };
    plot = <Plot fill data={traces} layout={layout} download={`${name || "Repairable model"} — overhaul cost rate`} />;
  }

  return (
    <PlotPanel
      className="rec-plan-panel"
      sideClassName="rec-plan-side"
      plot={
        <PlotCard title="Long-run cost rate against the overhaul interval">
          {plot || (
            <EmptyState card={false} className="rec-plan-before"
                        body={result && !opt ? (none?.limit_cost_rate != null ? "No finite optimal overhaul or replacement interval to plot." : result.reason) : "Enter the cost of a repair and of an overhaul or replacement to see the cost rate at each interval and the cheapest one."} />
          )}
        </PlotCard>
      }
      side={
        <>
          <Panel mode="inline" compact className="mf-flex-none rec-plan-form" title="Optimal overhaul or replacement interval">
            <p className="text-muted sm mf-pad">Minimal repair between renewals; an overhaul or a replacement makes the system as good as new.</p>
            <div className="rec-oh-inputs">
              <Field size="compact" label={costLabel("Repair cost per failure", workspaceCurrency())}>
                <TextInput type="number" inputMode="decimal" min="0" step="any" value={cr} onChange={(e) => setCr(e.target.value)} />
              </Field>
              <Field size="compact" label={costLabel("Overhaul or replacement cost", workspaceCurrency())}>
                <TextInput type="number" inputMode="decimal" min="0" step="any" value={co} onChange={(e) => setCo(e.target.value)} />
              </Field>
              <p className="text-muted sm">Same currency for both.</p>
              <button onClick={run} disabled={!canRun || loading}>
                {runLabel({ busy: loading })}
              </button>
            </div>
          </Panel>

          {error && <Callout tone="danger">{error}</Callout>}

          {result && !opt && none?.limit_cost_rate != null && (
            <ResultSummary
              stats={[
                { label: "Minimum cost rate", value: "No overhaul (repairs only)" },
                { label: "Repairs-only cost rate", value: formatCost(none.limit_cost_rate, workspaceCurrency(), { sig: 4 }),
                  hint: "the limit as the interval grows" },
              ]}
            />
          )}
          {opt && (
            <div className="stack gap-3" ref={answerRef}>
              <ResultSummary
                tone={beyond ? "caveat" : "neutral"}
                stats={[
                  { label: "Optimal overhaul or replacement interval", value: formatWithUnit(opt.interval, ut) },
                  // A labelled number (FLT-J06: "−26% repairs only over 97,400 hours" read as a broken sentence).
                  result.saving_pct != null && {
                    label: "Cost rate change against repairs only",
                    value: `${result.saving_pct > 0 ? "−" : result.saving_pct < 0 ? "+" : ""}${formatDecimals(Math.abs(result.saving_pct), { min: 0, max: 0 })}%`,
                    hint: `repairs only, costed over ${formatWithUnit(none?.horizon, ut)}`,
                  },
                  {
                    label: `Interval, ${LEVEL_TEXT} two-sided range`,
                    value: result.interval_range?.ci
                      ? `${formatWithUnit(result.interval_range.ci[0], ut)} to ${result.interval_range.ci[1] != null
                        ? formatWithUnit(result.interval_range.ci[1], ut) : "no upper limit"}`
                      : "—",
                    hint: result.interval_range?.reason || "From the fit's uncertainty",
                  },
                  { label: "Repairs between renewals", value: `≈ ${formatNumber(opt.expected_failures_per_cycle)}` },
                ]}
              >
                {beyond ? beyondDataWords(beyond, ut) : null}
              </ResultSummary>
              <ResultDetails
                rows={[
                  { label: "Cost rate at the optimum", value: formatCost(opt.cost_rate, workspaceCurrency(), { sig: 4 }) },
                  {
                    label: `Repairs only (to ${formatWithUnit(none?.horizon, ut)})`,
                    value: formatCost(none?.cost_rate, workspaceCurrency(), { sig: 4 }),
                  },
                ]}
              >
                <p className="text-muted sm mt-1 mb-0">Cost rates are long-run costs per {ut ? ut.replace(/s$/, "") : "unit of time"}.</p>
              </ResultDetails>
            </div>
          )}
        </>
      }
    />
  );
}
