import { useState } from "react";
import useShowAnswer from "../useShowAnswer.js";
import { runLabel } from "./ToolPage.jsx";
import Plot from "./Plot.jsx";
import { fitLine, optimumMarker, referenceShape } from "../plotTheme.js";
import { recurrentReleaseTime } from "../api.js";
import { unitInText } from "./unitText.js";
import { PlotCard, PlotPanel } from "./model/ModelLayouts.jsx";
import Panel from "./Panel.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import { formatBound, formatNumber, formatWithUnit } from "../format.js";
import { costLabel, formatCost, workspaceCurrency } from "../money.js";
import Callout from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";

const BINDING = { cost: "the least expected cost", reliability: "the reliability target", life: "the end of use" };

// The best time to stop testing and release (Okumoto and Goel 1980) for a
// saved software growth model: the expected cost of the faults found in
// testing, those left for use, and the testing itself, least where the
// fitted failure rate falls to the cost of a unit of testing over the extra
// cost of a fault found in use. Laid out like the Overhaul interval: the cost
// curve fills the tab, the costs and the answer beside it.
export default function RecurrentRelease({ modelId, unit: rawUnit, name = null, needsLife = false }) {
  const unit = rawUnit ? String(rawUnit).toLowerCase() : rawUnit;
  const ut = unit ? unitInText(unit) : "";
  const [test, setTest] = useState("");
  const [fix, setFix] = useState("");
  const [field, setField] = useState("");
  const [life, setLife] = useState("");
  const [rel, setRel] = useState("");
  const [mission, setMission] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const answerRef = useShowAnswer(result);
  const cur = workspaceCurrency();

  const canRun = Number(test) > 0 && Number(fix) >= 0 && fix !== "" && Number(field) > 0 && (!needsLife || Number(life) > 0);
  const run = async () => {
    setLoading(true);
    setError(null);
    try {
      const body = { test_cost: Number(test), fix_cost: Number(fix), field_cost: Number(field) };
      if (Number(life) > 0) body.life = Number(life);
      if (rel !== "" || mission !== "") Object.assign(body, { reliability: Number(rel), mission: Number(mission) });
      setResult(await recurrentReleaseTime(modelId, body));
    } catch (err) {
      setError(err.message);
      setResult(null);
    } finally {
      setLoading(false);
    }
  };

  const u = unit ? ` (${unit})` : "";
  let plot = null;
  if (result?.curve) {
    const c = result.curve;
    const shapes = [referenceShape({ x: result.time, line: { dash: "dot" } })];
    if (result.data_end != null) shapes.push(referenceShape({ x: result.data_end }));
    plot = (
      <Plot fill download={`${name || "Repairable model"} — release cost`}
            data={[
              fitLine({ x: c.t, y: c.cost, name: "Expected total cost" }),
              optimumMarker({ x: [result.time], y: [result.cost], name: "Release", text: [`Release ${formatNumber(result.time)}`] }),
            ]}
            layout={{
              xaxis: { title: { text: `Testing time at release${u}` } },
              yaxis: { title: { text: `Expected total cost (${cur})` }, rangemode: "tozero" },
              shapes,
            }} />
    );
  }
  const range = result?.ci
    ? formatBound(result.time, { lower: result.ci[0], upper: result.ci[1] }, { level: result.ci_level, unit: ut, form: "row" })
    : null;

  return (
    <PlotPanel
      className="rec-plan-panel"
      sideClassName="rec-plan-side"
      plot={
        <PlotCard title="Expected total cost against the release time">
          {plot || (
            <EmptyState card={false} className="rec-plan-before"
                        body="Enter the cost of a unit of testing time, of a fault fixed in testing and of a fault found in use to see the expected cost of releasing at each time, and the cheapest." />
          )}
        </PlotCard>
      }
      side={
        <>
          <Panel mode="inline" compact className="mf-flex-none rec-plan-form" title="Best release time">
            <p className="text-muted sm mf-pad">
              Faults found in testing are fixed; those left are found in use, at a higher cost.
            </p>
            <div className="rec-oh-inputs">
              <Field size="compact" label={costLabel(`Testing, per ${ut ? ut.replace(/s$/, "") : "unit of time"}`, cur)}>
                <TextInput type="number" inputMode="decimal" min="0" step="any" value={test} onChange={(e) => setTest(e.target.value)} />
              </Field>
              <Field size="compact" label={costLabel("A fault fixed in testing", cur)}>
                <TextInput type="number" inputMode="decimal" min="0" step="any" value={fix} onChange={(e) => setFix(e.target.value)} />
              </Field>
              <Field size="compact" label={costLabel("A fault found in use", cur)}>
                <TextInput type="number" inputMode="decimal" min="0" step="any" value={field} onChange={(e) => setField(e.target.value)} />
              </Field>
              {needsLife && (
                <Field size="compact" label={`In use until${u}`} help="On the test's clock. Musa-Okumoto's failures never stop, so the cost of use needs an end.">
                  <TextInput type="number" inputMode="decimal" min="0" step="any" value={life} onChange={(e) => setLife(e.target.value)} />
                </Field>
              )}
              <ResultDetails summary="Reliability target and end of use (optional)" open={!!(rel || mission || (!needsLife && life))}>
                {!needsLife && (
                  <Field size="compact" label={`In use until${u}`} optional help="On the test's clock; empty: in use for ever.">
                    <TextInput type="number" inputMode="decimal" min="0" step="any" value={life} onChange={(e) => setLife(e.target.value)} />
                  </Field>
                )}
                <Field size="compact" label="Reliability target" optional help="The chance of running the mission without a failure, e.g. 0.95. The release waits until it's met.">
                  <TextInput type="number" inputMode="decimal" min="0" max="1" step="any" value={rel} onChange={(e) => setRel(e.target.value)} />
                </Field>
                <Field size="compact" label={`Mission${u}`} optional>
                  <TextInput type="number" inputMode="decimal" min="0" step="any" value={mission} onChange={(e) => setMission(e.target.value)} />
                </Field>
              </ResultDetails>
              <p className="text-muted sm">Same currency for all three costs.</p>
              <button onClick={run} disabled={!canRun || loading}>{runLabel({ busy: loading })}</button>
            </div>
          </Panel>

          {error && <Callout tone="danger">{error}</Callout>}

          {result && (
            <div className="stack gap-3" ref={answerRef}>
              <ResultSummary
                stats={[
                  { label: "Release at", value: formatWithUnit(result.time, ut), hint: "testing time from the start" },
                  { label: "Release time range", value: range || "—",
                    hint: result.ci ? result.ci_method : result.ci_reason },
                  result.more != null && { label: "More testing than the data", value: formatWithUnit(result.more, ut) },
                  { label: "Expected total cost", value: formatCost(result.cost, cur, { sig: 4 }) },
                ].filter(Boolean)}
              />
              <ResultDetails
                rows={[
                  { label: "Set by", value: BINDING[result.binding] || result.binding },
                  { label: "Within 1% of the least cost", value: `${formatWithUnit(result.band[0], ut)} to ${formatWithUnit(result.band[1], ut)}` },
                  result.binding !== "cost" && { label: "Cheapest time, without the target", value: formatWithUnit(result.cost_time, ut) },
                  result.binding !== "cost" && { label: "Least cost, without the target", value: formatCost(result.least_cost, cur, { sig: 4 }) },
                  result.reliability_time != null && { label: "Reliability target met at", value: formatWithUnit(result.reliability_time, ut) },
                  { label: "Failure rate at release", value: `${formatNumber(result.rate_at_release, { sig: 3 })} per ${ut ? ut.replace(/s$/, "") : "unit of time"}` },
                ].filter(Boolean)}
              >
                <p className="text-muted sm mt-1 mb-0">{result.method}</p>
                <ul className="text-muted sm mb-0">
                  {(result.assumptions || []).map((a) => <li key={a}>{a}</li>)}
                </ul>
              </ResultDetails>
            </div>
          )}
        </>
      }
    />
  );
}
