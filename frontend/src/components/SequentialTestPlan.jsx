// Test planning › Sequential test: test, count failures as they come, and
// stop as soon as the evidence is clear either way (Wald's sequential test,
// stopped at the fixed-length test with the same risks).
import { RunButton } from "./ToolPage.jsx";
import { useState } from "react";
import Plot from "./Plot.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import { Assumptions, Field, PlanAnswer, PlanAnswerFor, TestPlanPythonButton, usePlan } from "./TestPlanShared.jsx";
import SaveAnalysisButton from "./SaveAnalysisButton.jsx";
import { formatNumber, formatPercentDecimals, formatWithUnit } from "../format.js";
import { DANGER, INK, SUCCESS, SURFACE, fitLine } from "../plotTheme.js";
import { given, num } from "../testPlanning.js";
import { samePlan, sequentialForm } from "../savedPlans.js";
import PercentField from "./PercentField.jsx";
import { readPercents } from "../percentForms.js";
import { unitInText } from "./unitText.js";
import Callout from "./ui/Callout.jsx";
import { CardHeader } from "./ui/Card.jsx";

const pct = (p) => (p == null ? "—" : formatPercentDecimals(p, { decimals: 1, trim: true }));

function BoundaryChart({ result }) {
  const b = result.boundaries;
  const mtbf = result.method === "mtbf";
  const x = mtbf ? b.failures : b.units;
  const line = (values, name, color) => ({
    type: "scatter",
    mode: "lines",
    name,
    line: { color, width: 2, shape: "hv" },
    x: mtbf ? values : x,
    y: mtbf ? b.failures : values,
    connectgaps: false,
    hovertemplate: mtbf
      ? `${name}: %{x:,.4~g} at %{y} failures<extra></extra>`
      : `${name}: %{y} failures at %{x} units<extra></extra>`,
  });
  const traces = [line(b.accept, "Accept line", SUCCESS), line(b.reject, "Reject line", DANGER)];
  const d = result.decision;
  if (d) {
    traces.push({
      type: "scatter",
      mode: "markers",
      name: `So far: ${d.verdict === "continue" ? "keep testing" : d.verdict}`,
      x: [mtbf ? d.test_time : d.units],
      y: [d.failures],
      cliponaxis: false,
      marker: { size: 12, color: INK, line: { color: SURFACE, width: 2 } },
    });
  }
  const layout = {
    height: 340,
    showlegend: true,
    xaxis: { title: { text: b.x_label }, rangemode: "tozero" },
    yaxis: { title: { text: "Failures" }, rangemode: "tozero", dtick: mtbf ? undefined : 1 },
  };
  return <Plot data={traces} layout={layout} download="Sequential test — accept and reject lines" />;
}

function OcCharts({ result }) {
  const oc = result.oc_curve;
  const mtbf = oc.x_kind === "mtbf";
  const u = result.unit ? ` (${result.unit})` : "";
  const xs = mtbf ? oc.x : oc.x.map((v) => v * 100);
  const xTitle = mtbf ? `True MTBF${u}` : "True reliability over one mission (%)";
  const xFmt = mtbf ? "%{x:,.4~g}" : "%{x:.4~g}%";
  const marks = (ys) => oc.points.map((pt, i) => ({
    type: "scatter",
    mode: "markers",
    name: pt.label,
    showlegend: false,
    x: [mtbf ? pt.x : pt.x * 100],
    y: [ys(pt, i)],
    cliponaxis: false,
    marker: { size: 11, color: pt.label === "Target" ? DANGER : SUCCESS, line: { color: SURFACE, width: 2 } },
    hovertemplate: `${pt.label}: ${xFmt}<extra></extra>`,
  }));
  const expectedAt = [result.expected.at_target, result.expected.at_good];
  return (
    <>
      <CardHeader level={3} spaced title="Operating characteristic" />
      <p className="text-muted sm mt-1 mb-0">
        The chance a design passes, against how good it really is. At the target it is the consumer&apos;s risk; one
        minus it at the good design is the producer&apos;s risk.
      </p>
      <Plot
        data={[
          fitLine({ name: "Chance of passing", showlegend: false, x: xs, y: oc.pass_probability,
            hovertemplate: `${xFmt}: passes %{y:.1%}<extra></extra>` }),
          ...marks((pt) => pt.pass_probability),
        ]}
        layout={{ height: 300, xaxis: { title: { text: xTitle } },
          yaxis: { title: { text: "Chance of passing" }, range: [0, 1.04], tickformat: ".0%" } }}
      />
      <CardHeader level={3} spaced title="How long it runs" />
      <p className="text-muted sm mt-1 mb-0">
        The average {mtbf ? "test time" : "number of units"} before the test decides, against how good the design
        really is. Designs near the middle take longest; clearly good or clearly bad ones are decided quickly.
      </p>
      <Plot
        data={[
          fitLine({ name: oc.expected_label, showlegend: false, x: xs, y: oc.expected,
            hovertemplate: `${xFmt}: %{y:,.4~g}<extra></extra>` }),
          ...marks((pt, i) => expectedAt[i]),
        ]}
        layout={{ height: 300, xaxis: { title: { text: xTitle } },
          yaxis: { title: { text: oc.expected_label }, rangemode: "tozero" } }}
      />
    </>
  );
}

// The name a saved rule starts with: what it shows, against what ("Sequential test: MTBF 60,000 vs 120,000 hours").
function seqName(i) {
  if (i.method === "mtbf") {
    return `Sequential test: MTBF ${formatNumber(i.mtbf)} vs ${formatNumber(i.good_mtbf)}${i.unit ? ` ${i.unit}` : ""}`;
  }
  return `Sequential test: reliability ${pct(i.reliability)} vs ${pct(i.good_reliability)}`;
}

// The plan's answer: the verdict so far (if failures were given), the lines,
// the operating characteristic and the assumptions. Shown on the tool and,
// read-only, on a saved sequential test (``actions`` are the tool's buttons).
export function SequentialResult({ result, actions = null }) {
  const u = result?.unit ? unitInText(result.unit) : "";
  const stats = result.method === "mtbf"
    ? [
        { label: "Good design, on average", value: formatWithUnit(result.expected.at_good, u) },
        { label: "Fixed-length test", value: formatWithUnit(result.expected.fixed_length, u) },
        { label: "Longest it runs", value: formatWithUnit(result.max_time, u) },
        { label: "Most failures", value: String(result.max_failures) },
      ]
    : [
        { label: "Good design, on average", value: `${formatNumber(result.expected.at_good)} units` },
        { label: "Fixed-length test", value: `${formatNumber(result.expected.fixed_length, { sig: 7 })} units` },
        { label: "Most units", value: formatNumber(result.max_units, { sig: 7 }) },
        { label: "Most failures", value: String(result.max_failures) },
      ];
  const verdict = result.decision;
  const tone = verdict ? { accept: "good", reject: "bad", continue: "caveat" }[verdict.verdict] : "neutral";
  return (
    <>
      <PlanAnswer
        result={result}
        stats={stats}
        tone={tone}
        note={verdict ? <b>{verdict.text}</b> : `Risks as run: a design at the target passes ${pct(
          result.consumer_risk)} of the time; a good design fails ${pct(result.producer_risk)}.`}
      />
      {actions}
      <BoundaryChart result={result} />
      <OcCharts result={result} />
      <Assumptions items={result.assumptions} />
    </>
  );
}

export default function SequentialTestPlan({ saved = null }) {
  // A saved plan opened again (?saved=) starts the form with its own inputs.
  const [start] = useState(() => (saved ? sequentialForm(saved.inputs) : {}));
  const [method, setMethod] = useState(start.method ?? "mtbf");
  const [target, setTarget] = useState(start.target ?? "1000");
  const [good, setGood] = useState(start.good ?? "2000");
  const [rTarget, setRTarget] = useState(start.rTarget ?? "90");
  const [rGood, setRGood] = useState(start.rGood ?? "97");
  const [confidence, setConfidence] = useState(start.confidence ?? "90");
  const [producerRisk, setProducerRisk] = useState(start.producerRisk ?? "10");
  const [unit, setUnit] = useState(start.unit ?? "hours");
  const [failuresSeen, setFailuresSeen] = useState(start.failuresSeen ?? "");
  const [seen, setSeen] = useState(start.seen ?? "");
  const { result, inputs, error, loading, run } = usePlan("sequential", saved);
  const mtbf = method === "mtbf";

  const pcts = readPercents("sequential", { rTarget, rGood, confidence, producerRisk },
    ["confidence", "producerRisk", ...(mtbf ? [] : ["rTarget", "rGood"])]);
  const f = pcts.fractions;
  const request = () => {
    const body = { method, confidence: f.confidence, producer_risk: f.producerRisk };
    if (mtbf) Object.assign(body, { mtbf: num(target), good_mtbf: num(good), unit: unit.trim() || null });
    else Object.assign(body, { reliability: f.rTarget, good_reliability: f.rGood });
    if (given(failuresSeen) || given(seen)) {
      body.failures_seen = num(failuresSeen) ?? 0;
      if (mtbf) body.time_seen = num(seen);
      else body.units_seen = num(seen);
    }
    return body;
  };
  const stale = !!result && !samePlan(request(), inputs);

  return (
    <div className="strategy-tool">
      <p className="tp-explain text-muted">
        A sequential test checks the evidence after every failure (and as test time builds up) and stops as soon
        as it is clear. Cross the green line and the design passes; cross the red line and it fails. On average
        it needs much less testing than a fixed-length test with the same risks, but you don&apos;t know the length
        in advance, so plan for the longest.
      </p>
      <div className="strategy-form">
        <div className="demo-toggles stack gap-4">
          <SegmentedControl
            label="Test type"
            showLabel
            value={method}
            onChange={setMethod}
            options={[
              { value: "mtbf", label: "MTBF (failures against test time)" },
              { value: "attribute", label: "Pass/fail (failures against units)" },
            ]}
          />
        </div>
        <div className="strategy-costs">
          {mtbf ? (
            <>
              <Field label="MTBF to demonstrate" value={target} onChange={setTarget} min="0" />
              <Field label="A good design's MTBF" value={good} onChange={setGood} min="0" />
              <Field label="Unit" type="text" value={unit} onChange={setUnit} placeholder="e.g. hours" />
            </>
          ) : (
            <>
              <PercentField label="Reliability to demonstrate" value={rTarget} onChange={setRTarget} check={pcts.checks.rTarget} />
              <PercentField label="A good design's reliability" value={rGood} onChange={setRGood} check={pcts.checks.rGood} />
            </>
          )}
          <PercentField label="Confidence" value={confidence} onChange={setConfidence} check={pcts.checks.confidence}
                        hint="One-sided: 100% − the consumer's risk" />
          <PercentField label="Producer's risk" value={producerRisk} onChange={setProducerRisk} check={pcts.checks.producerRisk} />
        </div>
        <div className="strategy-costs">
          <Field label="Failures so far (optional)" value={failuresSeen} onChange={setFailuresSeen} min="0" step="1" />
          <Field
            label={mtbf ? "Total test time so far" : "Units tested so far"}
            value={seen}
            onChange={setSeen}
            min="0"
            placeholder="optional"
          />
        </div>
        <p className="text-muted">
          The consumer&apos;s risk (one minus the confidence) is the chance a design only as good as the target
          passes. The producer&apos;s risk is the chance a good design fails. The closer the good design is to the
          target, the longer any test must run to tell them apart.
        </p>
        <RunButton onClick={() => run(request())} busy={loading} stale={stale} disabled={!pcts.ready} />
      </div>

      {error && <Callout tone="danger">{error}</Callout>}
      {result && (
        <PlanAnswerFor stale={stale}>
          <SequentialResult result={result} actions={inputs && (
            <div className="row tp-actions">
              <SaveAnalysisButton kind="sequential_test" inputs={inputs} defaultName={seqName(inputs)} />
              <TestPlanPythonButton kind="sequential" inputs={inputs} />
            </div>
          )} />
        </PlanAnswerFor>
      )}
    </div>
  );
}
