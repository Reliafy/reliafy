import { RunButton } from "./ToolPage.jsx";
import { useEffect, useState } from "react";
import DemoTestResult from "./DemoTestResult.jsx";
import DemoShapeSource, { fmtBeta } from "./DemoShapeSource.jsx";
import SaveAnalysisButton from "./SaveAnalysisButton.jsx";
import { TestPlanPythonButton } from "./TestPlanShared.jsx";
import { demonstrationTest, getModel } from "../api.js";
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
export default function DemonstrationTest({ initial = null }) {
  const [method, setMethod] = useState("attribute");
  const [solveFor, setSolveFor] = useState("units");
  const [target, setTarget] = useState(initial?.target || "reliability");
  const [bLife, setBLife] = useState(initial?.bLife || "10");
  const [reliability, setReliability] = useState("95");
  const [confidence, setConfidence] = useState(initial?.confidence || "90");
  const [missionTime, setMissionTime] = useState(initial?.missionTime || "1000");
  const [unit, setUnit] = useState(initial?.unit || "hours");
  // β from a saved model (or the fit the requirement came from), and which
  // end of it to plan with.
  const [betaSrc, setBetaSrc] = useState(initial?.beta || null);
  const [betaBound, setBetaBound] = useState("estimate");
  const [failures, setFailures] = useState("0");
  const [multiple, setMultiple] = useState("1");
  const [shape, setShape] = useState("");
  const [units, setUnits] = useState("20");
  const [mtbf, setMtbf] = useState("1000");
  const [design, setDesign] = useState("");
  const [producerRisk, setProducerRisk] = useState("");
  // MTBF tests: stop at a set time (the usual) or at the last failure allowed.
  const [stopAt, setStopAt] = useState("time");
  const [result, setResult] = useState(null);
  const [inputs, setInputs] = useState(null);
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
        if (live && src) setBetaSrc(src);
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [initialModel]);

  const attribute = method === "attribute";
  const byTime = attribute && solveFor === "test_time";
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
  const twoRisk = producerRisk !== "" && producerRisk != null;
  // The percentages on screen, typed as 95 and sent as 0.95 (percent.js).
  const pcts = readPercents(
    "demonstration",
    { reliability, confidence, design, producerRisk, bLife },
    ["confidence", "producerRisk", ...(attribute ? ["design", byB ? "bLife" : "reliability"] : [])],
  );
  const f = pcts.fractions;

  const buildBody = () => {
    const body = {
      method,
      confidence: f.confidence,
      failures: num(failures) ?? 0,
      unit: unit.trim() || null,
    };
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
      Object.assign(body, { mtbf: num(mtbf), units: num(units), design_mtbf: num(design) });
      if (stopAt === "failure") body.failure_terminated = true;
    }
    return body;
  };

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
    ? result.method === "mtbf"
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
              label="The test stops"
              showLabel
              value={stopAt}
              onChange={setStopAt}
              options={[
                { value: "time", label: "At a set test time" },
                { value: "failure", label: "At the last failure allowed" },
              ]}
            />
          )}
          {attribute && (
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

        <div className="strategy-costs">
          {byB
            ? <PercentField label="B-life (% failed)" value={bLife} onChange={setBLife} check={pcts.checks.bLife} />
            : attribute
            ? <PercentField label="Target reliability" value={reliability} onChange={setReliability} check={pcts.checks.reliability} />
            : field("MTBF to demonstrate", mtbf, setMtbf, { min: "0" })}
          {byB && field("Life required", missionTime, setMissionTime, { min: "0" })}
          <PercentField label="Confidence" value={confidence} onChange={setConfidence} check={pcts.checks.confidence}
                        hint="One-sided: a lower bound on what it demonstrates" />
          {attribute && !byB && field("Mission time (optional)", missionTime, setMissionTime, { min: "0" })}
          <Field label="Unit">
            <TextInput placeholder="e.g. hours" value={unit} onChange={(e) => setUnit(e.target.value)} />
          </Field>
          {field("Failures allowed", twoRisk ? "" : failures, setFailures, {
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
          {(byTime || !attribute) &&
            field(attribute ? "Units available" : "Units on test (optional)", units, setUnits, { min: "1", step: "1" })}
          {attribute &&
            field(byTime || Number(multiple) !== 1 ? "Weibull shape β" : "Weibull shape β (optional)", shapeShown, setShapeByHand, {
              min: "0",
              placeholder: "e.g. 2",
            })}
          {attribute
            ? <PercentField label={twoRisk ? "Good design's reliability" : "Design's true reliability (optional)"}
                value={design} onChange={setDesign} check={pcts.checks.design} placeholder="e.g. 99" />
            : field(twoRisk ? "Good design's MTBF" : "Design's true MTBF (optional)", design, setDesign, {
                min: "0",
                placeholder: "e.g. 3000",
              })}
          <PercentField label="Producer's risk (optional)" value={producerRisk} onChange={setProducerRisk}
            check={pcts.checks.producerRisk} placeholder="e.g. 20" />
        </div>
        {attribute && (
          <DemoShapeSource source={betaSrc} onSource={onSource} bound={betaBound} onBound={setBetaBound} />
        )}
        {attribute && (
          <p className="text-muted">
            {byTime
              ? "Solving for the test time per unit trades time for units, which depends on the Weibull shape β of the lifetime (assumed known)."
              : `Testing each unit for longer than ${byB ? "the life" : "one mission"} needs fewer units when the Weibull shape β is known (Weibayes). Leave the length at 1 for a plain success-run / binomial test.`}
          </p>
        )}
        {!attribute && stopAt === "failure" && (
          <p className="text-muted">
            A failure-terminated test runs until a set number of failures and passes if the last one comes late
            enough. It needs at least one failure allowed, and plans with a producer&apos;s risk are time-terminated.
          </p>
        )}
        <p className="text-muted">
          {twoRisk
            ? "With a producer’s risk, the plan chooses the failures allowed."
            : "A test sized for the consumer’s risk alone often fails a good design. Give a good design and a producer’s risk (e.g. 20%) for a plan that keeps both."}
        </p>
        <RunButton onClick={run} busy={loading} disabled={!pcts.ready} />
      </div>

      {error && <Callout tone="danger">{error}</Callout>}

      {result && (
        <DemoTestResult
          result={result}
          actions={inputs && (
            <>
              <SaveAnalysisButton kind="demonstration_test" inputs={inputs} defaultName={defaultName} />
              <TestPlanPythonButton kind="demonstration" inputs={inputs} />
            </>
          )}
        />
      )}
    </div>
  );
}
