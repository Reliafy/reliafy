import { useEffect, useState } from "react";
import { RunButton } from "./ToolPage.jsx";
import DemoTestResult from "./DemoTestResult.jsx";
import DemoShapeSource, { fmtBeta } from "./DemoShapeSource.jsx";
import SaveAnalysisButton from "./SaveAnalysisButton.jsx";
import { PlanAnswerFor, TestPlanPythonButton } from "./TestPlanShared.jsx";
import { demoForm, samePlan } from "../savedPlans.js";
import { finishedName } from "../finishedTest.js";
import { demonstrationTest, getModel } from "../api.js";
import { sourceTimeWords } from "../modelAdjust.js";
import { betaSource, bLabel } from "../requirement.js";
import { formatNumber, formatPercentDecimals } from "../format.js";
import { unitInText } from "./unitText.js";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import PercentField from "./PercentField.jsx";
import { readPercents } from "../percentForms.js";
import { percentApiMessage } from "../percent.js";
import Callout from "./ui/Callout.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";

const num = (s) => (s === "" || s == null ? null : Number(s));

// Demonstration test planner: how many units to test, for how long, with how
// many failures allowed, to show a reliability (or a B-life) at a confidence
// (SurPyval's test planning). Needs no saved model; ``initial`` (from
// requirement.js's parseDemoPrefill) starts it from a link: a requirement
// (#295: the B-life, its life, the confidence), the model's unit and its β.
// ``saved`` ({ inputs, results }) opens a saved one again. It also reads a test
// that is over ("Read a finished test"): units or time and the failures seen in,
// what they show out.
export default function DemonstrationTest({ initial: link = null, saved = null }) {
  const [initial] = useState(() => (saved ? demoForm(saved.inputs) : link));
  const [reading, setReading] = useState(!!initial?.reading);
  const [method, setMethod] = useState(initial?.method || "attribute");
  const [solveFor, setSolveFor] = useState(initial?.solveFor || "units");
  const [target, setTarget] = useState(initial?.target || "reliability");
  const [bLife, setBLife] = useState(initial?.bLife || "10");
  const [reliability, setReliability] = useState(initial?.reliability ?? "95");
  const [confidence, setConfidence] = useState(initial?.confidence || "90");
  const [missionTime, setMissionTime] = useState(initial?.missionTime ?? "1000");
  const [unit, setUnit] = useState(initial?.unit ?? "hours");
  // β from a saved model (or the fit the requirement came from), and which
  // end of it to plan with.
  const [betaSrc, setBetaSrc] = useState(initial?.beta || null);
  const [betaBound, setBetaBound] = useState("estimate");
  // An adjusted model's factor on its original's life, so each unit's time is also given at the original's conditions.
  const [adjusted, setAdjusted] = useState(null);
  const [failures, setFailures] = useState(initial?.failures ?? "0");
  const [multiple, setMultiple] = useState(initial?.multiple ?? "1");
  const [shape, setShape] = useState(initial?.shape ?? "");
  const [units, setUnits] = useState((initial?.method !== "mtbf" && initial?.units) || "20");
  // An MTBF plan's units on test: only for the time each one runs, so left empty until given.
  const [onTest, setOnTest] = useState((initial?.method === "mtbf" && initial.units) || "");
  const [mtbf, setMtbf] = useState(initial?.mtbf ?? "1000");
  const [testTime, setTestTime] = useState(initial?.testTime ?? "");
  const [design, setDesign] = useState(initial?.design ?? "");
  const [producerRisk, setProducerRisk] = useState(initial?.producerRisk ?? "");
  // MTBF tests: stop at a set time (the usual) or at the last failure allowed.
  const [stopAt, setStopAt] = useState(initial?.stopAt || "time");
  const [result, setResult] = useState(saved?.results || null);
  const [inputs, setInputs] = useState(saved?.inputs || null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  // The requirement's model: its β, when it's a Weibull.
  const initialModel = initial?.modelId;
  useEffect(() => {
    if (!initialModel) return undefined;
    let live = true;
    getModel(initialModel)
      .then((full) => {
        const src = betaSource(full.results, full.name, initialModel);
        if (!live) return;
        if (src) setBetaSrc(src);
        if (full.results?.adjusted) setAdjusted(full.results);
        // A link with no unit: the model's own, not the example's hours.
        if (!initial.unit && full.results?.unit) setUnit(unitInText(full.results.unit));
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [initialModel]);

  // Read on its own, a test isn't judged against a target nobody typed: the form's example ones go.
  // After a plan it starts from the plan's numbers, and says so.
  const setReadIt = (on) => {
    setReading(on);
    if (initial || inputs) return;
    if (on) {
      if (reliability === "95") setReliability("");
      if (mtbf === "1000") setMtbf("");
    } else {
      if (reliability === "") setReliability("95");
      if (mtbf === "") setMtbf("1000");
    }
  };
  const fromPlan = reading && inputs && !inputs.finished;

  const attribute = method === "attribute";
  const byTime = attribute && !reading && solveFor === "test_time";
  const byB = attribute && target === "b_life";
  const betaValue = betaSrc ? (betaBound === "lower" && betaSrc.lower != null ? betaSrc.lower : betaSrc.estimate) : null;
  const onSource = (src, srcUnit) => {
    setBetaSrc(src);
    setBetaBound("estimate");
    if (src && srcUnit && !initial?.unit) setUnit(srcUnit);
  };
  // Typing a β by hand lets go of the model's.
  const setShapeByHand = (v) => {
    setBetaSrc(null);
    setShape(v);
  };
  const shapeShown = betaSrc ? fmtBeta(betaValue) : shape;
  // Both risks (#223): the plan chooses the failures allowed.
  const twoRisk = !reading && producerRisk !== "" && producerRisk != null;
  // Read back without a target, a test still says what it shows.
  const noTarget = reading && attribute && !byB && reliability.trim() === "";
  // The percentages on screen, typed as 95 and sent as 0.95 (percent.js).
  const pcts = readPercents(
    "demonstration",
    { reliability, confidence, design, producerRisk, bLife },
    ["confidence", ...(reading ? [] : ["producerRisk"]),
      ...(attribute && !reading ? ["design"] : []), ...(attribute && !noTarget ? [byB ? "bLife" : "reliability"] : [])],
  );
  const f = pcts.fractions;

  const buildBody = () => {
    const body = {
      method,
      confidence: f.confidence,
      failures: num(failures) ?? 0,
      unit: unit.trim() || null,
    };
    if (reading) {
      body.finished = true;
      if (attribute) {
        Object.assign(body, { units: num(units), mission_time: num(missionTime), test_multiple: num(multiple) ?? 1,
          shape: betaSrc ? betaValue : num(shape) });
        if (byB) body.b_life = num(bLife);
        else if (!noTarget) body.reliability = f.reliability;
      } else {
        Object.assign(body, { test_time: num(testTime), mtbf: num(mtbf) });
        if (stopAt === "failure") body.failure_terminated = true;
      }
      return body;
    }
    if (twoRisk) body.producer_risk = f.producerRisk;
    if (attribute) {
      Object.assign(body, {
        mission_time: num(missionTime),
        shape: betaSrc ? betaValue : num(shape),
        design_reliability: f.design,
      });
      if (byB) body.b_life = num(bLife);
      else body.reliability = f.reliability;
      if (betaSrc) {
        body.shape_model = betaSrc.name;
        if (betaSrc.lower != null && betaSrc.upper != null) body.shape_interval = [betaSrc.lower, betaSrc.upper];
      }
      if (byTime) body.units = num(units);
      else body.test_multiple = num(multiple) ?? 1;
    } else {
      Object.assign(body, { mtbf: num(mtbf), units: num(onTest), design_mtbf: num(design) });
      if (stopAt === "failure") body.failure_terminated = true;
    }
    return body;
  };

  const stale = !!result && !samePlan(buildBody(), inputs);

  const run = async () => {
    setLoading(true);
    setError(null);
    try {
      const body = buildBody();
      const res = await demonstrationTest(body);
      setResult(res);
      setInputs(body);
    } catch (err) {
      setError(percentApiMessage(err.message));
      setResult(null);
      setInputs(null);
    } finally {
      setLoading(false);
    }
  };

  const field = (label, value, set, props = {}) => (
    <Field label={label}>
      <TextInput type="number" step="any" value={value} onChange={(e) => set(e.target.value)} {...props} />
    </Field>
  );

  const defaultName = result
    ? result.finished ? finishedName(result)
      : result.method === "mtbf"
      ? `MTBF test: ${result.mtbf} ${unitInText(result.unit)}`.trim()
      : result.b_life != null
      ? `Demonstration test: ${bLabel(result.b_life)} ≥ ${[formatNumber(result.mission_time), unitInText(result.unit)]
          .filter(Boolean).join(" ")} at ${formatPercentDecimals(result.confidence, { decimals: 4, trim: true })}`
      : `Demonstration test: R ${formatPercentDecimals(result.reliability, { decimals: 4, trim: true })} at ${formatPercentDecimals(result.confidence, { decimals: 4, trim: true })}`
    : "";

  return (
    <div className="strategy-tool">
      <div className="strategy-form">
        <div className="demo-toggles stack gap-4">
          <SegmentedControl
            label="The test"
            showLabel
            value={reading ? "read" : "plan"}
            onChange={(v) => setReadIt(v === "read")}
            options={[
              { value: "plan", label: "Plan it" },
              { value: "read", label: "Read a finished test" },
            ]}
          />
          <SegmentedControl
            label="Test type"
            showLabel
            value={attribute ? "attribute" : "mtbf"}
            onChange={setMethod}
            options={[
              { value: "attribute", label: "Pass/fail (reliability)" },
              { value: "mtbf", label: "MTBF (constant rate)" },
            ]}
          />
          {attribute && (
            <SegmentedControl
              label="Requirement"
              showLabel
              value={byB ? "b_life" : "reliability"}
              onChange={setTarget}
              options={[
                { value: "reliability", label: "Reliability over a mission" },
                { value: "b_life", label: "B-life (e.g. B10 ≥ a life)" },
              ]}
            />
          )}
          {!attribute && (
            <SegmentedControl
              label={reading ? "The test stopped" : "The test stops"}
              showLabel
              value={stopAt}
              onChange={setStopAt}
              options={[
                { value: "time", label: "At a set test time" },
                { value: "failure", label: reading ? "At its last failure" : "At the last failure allowed" },
              ]}
            />
          )}
          {attribute && !reading && (
            <SegmentedControl
              label="Solve for"
              showLabel
              value={byTime ? "test_time" : "units"}
              onChange={setSolveFor}
              options={[
                { value: "units", label: "Units to test" },
                { value: "test_time", label: "Test time per unit" },
              ]}
            />
          )}
        </div>

        {fromPlan && (
          <p className="text-muted sm m-0">
            Filled in from your plan: check {attribute ? "the units tested and the test length" : "the target"} against
            what was run.
          </p>
        )}
        {reading && (
          <div className="strategy-costs">
            {attribute
              ? field("Units tested", units, setUnits, { min: "1", step: "1" })
              : field("Total test time, all units", testTime, setTestTime, { min: "0", placeholder: "e.g. 1945" })}
            {field("Failures seen", failures, setFailures, { min: "0", step: "1" })}
          </div>
        )}
        <div className="strategy-costs">
          {byB
            ? <PercentField label="B-life (% failed)" value={bLife} onChange={setBLife} check={pcts.checks.bLife} />
            : attribute
            ? <PercentField label={reading ? "Target reliability (optional)" : "Target reliability"} value={reliability}
                            onChange={setReliability} check={pcts.checks.reliability} optional={reading}
                            placeholder={reading ? "e.g. 95" : undefined} />
            : field(reading ? "Target MTBF (optional)" : "MTBF to demonstrate", mtbf, setMtbf, { min: "0" })}
          {byB && field("Life required", missionTime, setMissionTime, { min: "0" })}
          <PercentField label="Confidence" value={confidence} onChange={setConfidence} check={pcts.checks.confidence}
                        hint="One-sided: a lower bound on what it demonstrates" />
          {attribute && !byB && field("Mission time (optional)", missionTime, setMissionTime, { min: "0" })}
          <Field label="Unit">
            <TextInput placeholder="e.g. hours" value={unit} onChange={(e) => setUnit(e.target.value)} />
          </Field>
          {!reading && field("Failures allowed", twoRisk ? "" : failures, setFailures, {
            min: "0",
            max: "100",
            step: "1",
            disabled: twoRisk,
            placeholder: twoRisk ? "chosen by the plan" : undefined,
          })}
        </div>

        <div className="strategy-costs">
          {attribute && !byTime &&
            field(byB ? "Test length per unit (× the life)" : "Test length per unit (× mission)", multiple, setMultiple, { min: "0.01", max: "100" })}
          {byTime && field("Units available", units, setUnits, { min: "1", step: "1" })}
          {!reading && !attribute && field("Units on test (optional)", onTest, setOnTest, { min: "1", step: "1", placeholder: "e.g. 20" })}
          {attribute &&
            field(byTime || Number(multiple) !== 1 ? "Weibull shape β" : "Weibull shape β (optional)", shapeShown, setShapeByHand, {
              min: "0",
              placeholder: "e.g. 2",
            })}
          {reading ? null : attribute
            ? <PercentField label={twoRisk ? "Good design's reliability" : "Design's true reliability (optional)"}
                value={design} onChange={setDesign} check={pcts.checks.design} placeholder="e.g. 99" />
            : field(twoRisk ? "Good design's MTBF" : "Design's true MTBF (optional)", design, setDesign, {
                min: "0",
                placeholder: "e.g. 3000",
              })}
          {!reading && (
            <PercentField label="Producer's risk (optional)" value={producerRisk} onChange={setProducerRisk}
              check={pcts.checks.producerRisk} placeholder="e.g. 20" />
          )}
        </div>
        {attribute && (
          <DemoShapeSource source={betaSrc} onSource={onSource} bound={betaBound} onBound={setBetaBound} />
        )}
        {reading && (
          <p className="text-muted">
            {attribute
              ? "Every unit ran the same length and passed or failed. For units that ran for different times, fit their times as a model instead."
              : "Every unit's time on test added up, with failed units repaired or replaced and put back on test."}
          </p>
        )}
        {attribute && !reading && (
          <p className="text-muted">
            {byTime
              ? "Solving for the test time per unit trades time for units, which depends on the Weibull shape β of the lifetime (assumed known)."
              : `Testing each unit for longer than ${byB ? "the life" : "one mission"} needs fewer units when the Weibull shape β is known (Weibayes). Leave the length at 1 for a plain success-run / binomial test.`}
          </p>
        )}
        {!attribute && !reading && stopAt === "failure" && (
          <p className="text-muted">
            A failure-terminated test runs until a set number of failures and passes if the last one comes late
            enough. It needs at least one failure allowed, and plans with a producer&apos;s risk are time-terminated.
          </p>
        )}
        {!reading && (
          <p className="text-muted">
            {twoRisk
              ? "With a producer’s risk, the plan chooses the failures allowed."
              : "A test sized for the consumer’s risk alone often fails a good design. Give a good design and a producer’s risk (e.g. 20%) for a plan that keeps both."}
          </p>
        )}
        <RunButton onClick={run} busy={loading} stale={stale} disabled={!pcts.ready} />
      </div>

      {error && <Callout tone="danger">{error}</Callout>}

      {result && (
        <PlanAnswerFor stale={stale}>
          <DemoTestResult
            result={result}
            timeNote={betaSrc && adjusted && unitInText(result.unit || "") === unitInText(adjusted.unit || "")
              ? sourceTimeWords(adjusted, result.test_time_per_unit, result.unit) : null}
            actions={inputs && (
              <>
                <SaveAnalysisButton kind="demonstration_test" inputs={inputs} defaultName={defaultName} />
                <TestPlanPythonButton kind="demonstration" inputs={inputs} />
              </>
            )}
          />
        </PlanAnswerFor>
      )}
    </div>
  );
}
