import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import useShowAnswer from "../useShowAnswer.js";
import { runLabel } from "./ToolPage.jsx";
import { recurrentReleaseTime } from "../api.js";
import { unitInText } from "./unitText.js";
import { PlotCard, PlotPanel } from "./model/ModelLayouts.jsx";
import Panel from "./Panel.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { ResultDetails } from "./ui/ResultSummary.jsx";
import { costLabel, workspaceCurrency } from "../money.js";
import { ReleaseFigures, ReleasePlot } from "./ReleaseResult.jsx";
import SaveAnalysisButton from "./SaveAnalysisButton.jsx";
import { RELEASE_ASKS as ASKS } from "../releaseResult.js";
import Callout from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";

// The best time to stop testing and release (Okumoto and Goel 1980) for a
// saved software growth model: the expected cost of the faults found in
// testing, those left for use, and the testing itself, least where the
// fitted failure rate falls to the cost of a unit of testing over the extra
// cost of a fault found in use. Laid out like the Overhaul interval: the cost
// curve fills the tab, the costs and the answer beside it.
export default function RecurrentRelease({ modelId, unit: rawUnit, name = null, needsLife = false }) {
  const unit = rawUnit ? String(rawUnit).toLowerCase() : rawUnit;
  const ut = unit ? unitInText(unit) : "";
  // The figures typed are kept in the address once calculated, so a reload, Back or a link shows the same answer.
  const [params, setParams] = useSearchParams();
  const asked = (key) => params.get(ASKS[key]) || "";
  const [test, setTest] = useState(() => asked("test_cost"));
  const [fix, setFix] = useState(() => asked("fix_cost"));
  const [field, setField] = useState(() => asked("field_cost"));
  const [life, setLife] = useState(() => asked("life"));
  const [rel, setRel] = useState(() => asked("reliability"));
  const [mission, setMission] = useState(() => asked("mission"));
  const [week, setWeek] = useState(() => asked("per_week"));
  const [ran, setRan] = useState(null); // the figures the answer shown was worked out from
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
      if (Number(week) > 0) body.per_week = Number(week);
      if (rel !== "" || mission !== "") Object.assign(body, { reliability: Number(rel), mission: Number(mission) });
      setResult(await recurrentReleaseTime(modelId, body));
      setRan(body);
      setParams((p) => {
        const next = new URLSearchParams(p);
        for (const [key, name_] of Object.entries(ASKS)) {
          if (body[key] == null) next.delete(name_);
          else next.set(name_, String(body[key]));
        }
        return next;
      }, { replace: true, preventScrollReset: true });
    } catch (err) {
      setError(err.message);
      setResult(null);
    } finally {
      setLoading(false);
    }
  };

  // Asked for in the address: worked out as the page opens.
  const first = useRef(canRun && params.has(ASKS.test_cost));
  useEffect(() => {
    if (!first.current) return;
    first.current = false;
    run();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const u = unit ? ` (${unit})` : "";
  const plot = result?.curve ? <ReleasePlot result={result} unit={unit || ""} name={name} /> : null;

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
              <Field size="compact" label={costLabel(`Testing, per ${ut ? ut.replace(/s$/, "") : "unit of time"}`, cur)}
                     help={ut === "hours" ? "Per hour of testing, on the model's clock: divide a week's cost by the hours tested in a week." : null}>
                <TextInput type="number" inputMode="decimal" min="0" step="any" value={test} onChange={(e) => setTest(e.target.value)} />
              </Field>
              <Field size="compact" label={`Testing in a week${u}`} optional help="Gives the testing still to do in weeks too.">
                <TextInput type="number" inputMode="decimal" min="0" step="any" value={week} onChange={(e) => setWeek(e.target.value)} />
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
              <ReleaseFigures result={result} unit={unit || ""} />
              <div className="cluster">
                <SaveAnalysisButton kind="release_time" inputs={{ model_id: modelId, ...ran }}
                                    defaultName={`Release time${name ? ` · ${name}` : ""}`} />
              </div>
            </div>
          )}
        </>
      }
    />
  );
}
