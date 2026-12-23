import { runLabel } from "./ToolPage.jsx";
import { LEVEL_TEXT } from "../levels.js";
import { useEffect, useRef, useState } from "react";
import { positiveAsk } from "../urlAsks.js";
import Plot from "./Plot.jsx";
import { fitLine, optimumMarker, referenceShape } from "../plotTheme.js";
import { cheaperLimitWords, recordEndMarker, recordEndWords } from "../overhaulAnswer.js";
import { recurrentOverhaul } from "../api.js";
import { unitInText } from "./unitText.js";
import { PlotCard, PlotPanel } from "./model/ModelLayouts.jsx";
import Panel from "./Panel.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import { formatDecimals, formatNumber, formatWithUnit } from "../format.js";
import { costLabel, formatCost, workspaceCurrency } from "../money.js";
import { beyondDataWords, horizonWords, intervalRangeText } from "../recurrentResults.js";
import Callout from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import useShowAnswer from "../useShowAnswer.js";
import SaveAnalysisButton from "./SaveAnalysisButton.jsx";
import { overhaulReplaceInputs } from "../overhaulReplace.js";
import { keepTyped, lastTyped } from "../typedMemory.js";

// Optimal overhaul interval for a saved recurrent model: minimal repair between
// overhauls, an overhaul renews the system. Minimises the long-run cost rate
// (cr·Λ(T) + co) / T server-side (RePyability's Repairable). Styled like the
// Strategy › Optimal replacement tool: the answer first (#311), the cost-rate
// curve, the cost rates under Details. Laid out for the model frame's Plan
// ahead tab: the curve fills the tab, the costs and the answer beside it.
//
// ``model``: the model's reference (ModelPicker's repairableRef), so the answer can be saved as a strategy
// analysis: replace every T is Overhaul and replace with no overhauls, the same sums. ``systems``: how many
// systems it was fitted to; one system's age is where its record ends, so the time left is shown.
export default function RecurrentOverhaul({ modelId, unit: rawUnit, name = null, model = null, systems = null }) {
  const unit = rawUnit ? String(rawUnit).toLowerCase() : rawUnit;
  // ?repair=<cost>&overhaul=<cost> (urlAsks.js): the costs filled in and worked out as the tab opens.
  // Else as they were left (typedMemory.js): a reload used to empty them.
  const memory = `overhaul:${modelId}`;
  const [kept] = useState(() => lastTyped(memory));
  const [cr, setCr] = useState(() => positiveAsk("repair") || kept.cr || "");
  const [co, setCo] = useState(() => positiveAsk("overhaul") || kept.co || "");
  const [ran, setRan] = useState(null); // the costs the answer is for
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
      setRan({ cr, co });
    } catch (err) {
      setError(err.message);
      setResult(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (modelId && (cr || co)) keepTyped(memory, { cr, co, asked: !!result });
  }, [memory, modelId, cr, co, result]);

  const asked = useRef(!!((positiveAsk("repair") && positiveAsk("overhaul")) || (kept.asked && kept.cr && kept.co)));
  useEffect(() => {
    if (!asked.current || !modelId) return;
    asked.current = false;
    run();
  }, [modelId]); // eslint-disable-line react-hooks/exhaustive-deps

  const opt = result?.optimal;
  const answerRef = useShowAnswer(result);
  const beyond = result?.beyond_data;
  const none = result?.never_overhaul;
  const end = systems === 1 ? result?.at_end : null;
  const recordEnd = opt && recordEndWords(end, opt.interval, ut);
  const limit = opt && cheaperLimitWords(result.failure_limit, opt.cost_rate, { currency: workspaceCurrency(), unit: rawUnit, ut });
  const stale = !!ran && (ran.cr !== cr || ran.co !== co);
  let plot = null;
  if (opt && result.curve) {
    const c = result.curve;
    const traces = [
      fitLine({ x: c.t, y: c.cost_rate, name: "Cost rate", connectgaps: false }),
      // One system: where its record ends, so its age stands against the interval. Its label is put below the line,
      // out of the way of the optimum's.
      ...(end ? [recordEndMarker(end)] : []),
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
                {runLabel({ busy: loading, stale: !!result && stale })}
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
                  recordEnd,
                  // A labelled number (FLT-J06: "−26% repairs only over 97,400 hours" read as a broken sentence).
                  result.saving_pct != null && {
                    label: "Cost rate change against repairs only",
                    value: `${result.saving_pct > 0 ? "−" : result.saving_pct < 0 ? "+" : ""}${formatDecimals(Math.abs(result.saving_pct), { min: 0, max: 0 })}%`,
                    hint: `repairs only, costed over ${horizonWords(none?.horizon, opt.interval, ut)}`,
                  },
                  {
                    label: `Interval, ${LEVEL_TEXT} two-sided range`,
                    value: intervalRangeText(result.interval_range, ut) || "—",
                    hint: result.interval_range?.reason || "From the fit's uncertainty",
                  },
                  { label: "Repairs between renewals", value: `≈ ${formatNumber(opt.expected_failures_per_cycle)}` },
                ]}
              >
                {beyond ? beyondDataWords(beyond, ut) : null}
                {limit && <p className="m-0">{limit}</p>}
              </ResultSummary>
              <ResultDetails
                rows={[
                  end && {
                    label: `Renewed at the end of its record (${formatWithUnit(end.t, ut)})`,
                    value: `${formatCost(end.cost_rate, workspaceCurrency(), { sig: 4 })} (+${formatNumber(end.above_pct, { sig: 2 })}%)`,
                  },
                  { label: "Cost rate at the optimum", value: formatCost(opt.cost_rate, workspaceCurrency(), { sig: 4 }) },
                  {
                    label: `Repairs only (to ${formatWithUnit(none?.horizon, ut)})`,
                    value: formatCost(none?.cost_rate, workspaceCurrency(), { sig: 4 }),
                  },
                ].filter(Boolean)}
              >
                <p className="text-muted sm mt-1 mb-0">Cost rates are long-run costs per {ut ? ut.replace(/s$/, "") : "unit of time"}, not discounted.</p>
              </ResultDetails>
              {model && !stale && ran && (
                <div>
                  <SaveAnalysisButton kind="overhaul_replace" defaultName={`Overhaul or replace${name ? ` · ${name}` : ""}`}
                    inputs={overhaulReplaceInputs(model, { cost_repair: ran.cr, cost_replace: ran.co, replace_only: true }, unit, { either: true })} />
                </div>
              )}
            </div>
          )}
        </>
      }
    />
  );
}
