// Test planning › Comparison: "did the change work?" planning. Either old and
// new units side by side (a log-rank test), or one fleet's failure rate before
// and after a change (the exact test of two failure rates). The side-by-side
// plan can look at the failures a few times as they come in (group-sequential:
// stopping boundaries at each look, the most and the expected failures).
import { RunButton } from "./ToolPage.jsx";
import { useState } from "react";
import Plot from "./Plot.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import { Assumptions, Field, PlanAnswer, PlanAnswerFor, usePlan } from "./TestPlanShared.jsx";
import { formatNumber, formatWithUnit } from "../format.js";
import { REFERENCE, fitLine, optimumMarker } from "../plotTheme.js";
import { given, num } from "../testPlanning.js";
import { comparisonForm, samePlan } from "../savedPlans.js";
import PercentField from "./PercentField.jsx";
import { readPercents } from "../percentForms.js";
import { unitInText } from "./unitText.js";
import { Checkbox } from "./ui/Controls.jsx";
import Callout from "./ui/Callout.jsx";
import { CardHeader } from "./ui/Card.jsx";
import Reason from "./ui/Reason.jsx";
import SaveAnalysisButton from "./SaveAnalysisButton.jsx";
import { boundaryCells, falseFindingColumn } from "../comparisonBoundaries.js";

const pct = (p) => (p == null ? "—" : `${Math.round(p * 100)}%`);

// Unequal groups (DSC-J08): the plan's new units per old unit, shown when it isn't 1.
const ratioStat = (result) => (result?.allocation_ratio != null && result.allocation_ratio !== 1
  ? [{ label: "New units per old unit", value: formatNumber(result.allocation_ratio, { sig: 4 }) }] : []);

// A saved plan's starting name: what it compares and its size ("Comparison: 35% drop, 4 looks").
export function comparisonName(inputs) {
  const i = inputs || {};
  const ratio = i.kind === "rate_ratio" ? i.rate_ratio : i.hazard_ratio;
  const drop = Number.isFinite(Number(ratio)) && ratio != null ? `${formatNumber((1 - Number(ratio)) * 100, { sig: 3 })}% drop` : null;
  const looks = Number(i.looks) > 1 ? `${i.looks} looks` : null;
  return ["Comparison", [drop, looks].filter(Boolean).join(", ")].filter(Boolean).join(": ");
}

function Curve({ result }) {
  const c = result.curve;
  if (!c) return null;
  const isPower = Array.isArray(c.power);
  const ys = isPower ? c.power : c.detectable_drop;
  const traces = [fitLine({ name: c.y_label, showlegend: false, x: c.x, y: ys,
    hovertemplate: `%{x:,.4~g}: %{y:.0%}<extra></extra>` })];
  if (c.selected != null) {
    const i = c.x.reduce((best, v, j) => (Math.abs(v - c.selected) < Math.abs(c.x[best] - c.selected) ? j : best), 0);
    if (ys[i] != null) traces.push(optimumMarker({ name: "This plan", x: [c.x[i]], y: [ys[i]],
      hovertemplate: "This plan: %{y:.0%}<extra></extra>" }));
  }
  const shapes = isPower && c.target != null ? [{
    type: "line", xref: "paper", x0: 0, x1: 1, y0: c.target, y1: c.target,
    line: { color: REFERENCE, width: 1.5, dash: "dash" },
  }] : [];
  return (
    <>
      <CardHeader level={3} spaced title={isPower ? "Power against test size" : "What it can detect against test size"} />
      <p className="text-muted sm mt-1 mb-0">
        {isPower
          ? "The chance of detecting the change, against how much testing you do. The dashed line is the power asked for."
          : "The smallest drop in the failure rate that would reliably show, against the operating time after the change."}
      </p>
      <Plot
        data={traces}
        layout={{ height: 300, showlegend: false, shapes, xaxis: { title: { text: c.x_label }, type: "log" },
          yaxis: { title: { text: c.y_label }, range: [0, 1.04], tickformat: ".0%" } }}
      />
    </>
  );
}

// The group-sequential plan's boundaries, one row per look.
function Boundaries({ result, futilityLeftOut = false }) {
  const gs = result.group_sequential;
  if (!gs) return null;
  const cmp = result.hazard_ratio < 1 ? "≤" : "≥";
  const fut = result.hazard_ratio < 1 ? "≥" : "≤";
  const falseCol = falseFindingColumn(result);
  return (
    <>
      <CardHeader level={3} spaced title="Stopping boundaries" />
      <p className="text-muted sm mt-1 mb-0">
        {gs.boundary_name}{gs.futility ? ", with a non-binding futility boundary" : ""}. Hazard ratio is new over old;
        z is the log-rank statistic, signed so that large values favour the change. With the change, crossing the
        boundary is a finding for it; the test also ends at the last look without one. {falseCol.note}
        {!gs.futility && futilityLeftOut && " No futility boundary: it needs a one-sided test."}
      </p>
      <div className="table-scroll mt-2">
        <table className="table table-numbers">
          <thead>
            <tr>
              <th>Look</th>
              <th className="num">Failures</th>
              <th className="num">Stop for the change<span className="th-unit">hazard ratio {cmp}</span></th>
              <th className="num">Efficacy boundary<span className="th-unit">z ≥</span></th>
              <th className="num">Nominal p</th>
              {gs.futility && <th className="num">Stop for futility<span className="th-unit">hazard ratio {fut}</span></th>}
              {gs.futility && <th className="num">Futility boundary<span className="th-unit">z ≤</span></th>}
              <th className="num">Chance of crossing the boundary<span className="th-unit">with the change</span></th>
              <th className="num">{falseCol.title}<span className="th-unit">{falseCol.unit}</span></th>
              <th className="num">Chance the test ends here<span className="th-unit">with the change</span></th>
              <th className="num">Chance the test ends here<span className="th-unit">without it</span></th>
            </tr>
          </thead>
          <tbody>
            {/* Each column at one set of decimals, with a true minus (comparisonBoundaries.js, DES-J11). */}
            {gs.rows.map((row) => {
              const c = boundaryCells(row);
              return (
                <tr key={row.look}>
                  <td>{c.look}</td>
                  <td className="num">{c.events}</td>
                  <td className="num">{c.efficacyHr}</td>
                  <td className="num">{c.efficacyZ}</td>
                  <td className="num">{c.p}</td>
                  {gs.futility && <td className="num">{c.futilityHr}</td>}
                  {gs.futility && <td className="num">{c.futilityZ}</td>}
                  <td className="num">{c.crossWith}</td>
                  <td className="num">{c.crossWithout}</td>
                  <td className="num">{c.endWith}</td>
                  <td className="num">{c.endWithout}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}

// A comparison plan's answer: its figures, the stopping boundaries, the curve and the assumptions. Also
// what a saved Comparison analysis shows (StrategyAnalysisPage, a shared link).
export function ComparisonResult({ result, inputs = null, futilityLeftOut = false, actions = null }) {
  const u = result?.unit ? unitInText(result.unit) : "";
  let stats = null;
  if (result?.group_sequential) {
    const gs = result.group_sequential;
    stats = [
      { label: "Most failures", value: formatNumber(gs.max_events, { sig: 7 }) },
      { label: "Units (new / old)", value: `${formatNumber(result.units_new, { sig: 7 })} / ${formatNumber(result.units_old, { sig: 7 })}` },
      // At the stop under each case (DES-J11): without the change a futility stop can end the test sooner,
      // so its figure can be the lower of the two.
      { label: "Expected failures when the test stops, with the change", value: formatNumber(gs.expected_events_with_change, { sig: 3 }) },
      { label: "Expected failures when the test stops, without it", value: formatNumber(gs.expected_events_no_change, { sig: 3 }) },
      ...ratioStat(result),
    ];
  } else if (result?.kind === "logrank") {
    stats = [
      { label: "Failures needed", value: formatNumber(result.events, { sig: 7 }) },
      { label: "New units", value: formatNumber(result.units_new, { sig: 7 }) },
      { label: "Old units", value: formatNumber(result.units_old, { sig: 7 }) },
      { label: "Power", value: pct(result.power) },
      ...ratioStat(result),
    ];
  } else if (result) {
    stats = [
      { label: "Failure rate before", value: `${formatNumber(result.rate_before * 1000)} per 1,000${u ? ` ${u}` : ""}` },
      result.solve_for === "exposure"
        ? { label: "Operating time after", value: result.exposure_after == null ? "Not reachable" : formatWithUnit(result.exposure_after, u) }
        : { label: "Operating time after", value: formatWithUnit(result.exposure_after, u) },
      result.solve_for === "detectable"
        ? { label: "Smallest detectable drop", value: result.detectable_ratio == null ? "—" : pct(1 - result.detectable_ratio) }
        : { label: "Change to detect", value: `${pct(Math.abs(1 - result.rate_ratio))} ${result.rate_ratio < 1 ? "drop" : "rise"}` },
      result.solve_for === "power" && { label: "Power", value: pct(result.power) },
    ].filter(Boolean);
  }
  const tone = result && ((result.solve_for === "exposure" && result.exposure_after == null)
    || (result.power != null && result.solve_for === "power" && result.power < (result.power_target ?? 0.8)))
    ? "caveat" : "neutral";

  return (
    <>
      <PlanAnswer kind={inputs ? "comparison" : null} inputs={inputs} result={result} stats={stats} tone={tone} note={result.note || null} />
      {actions}
      <Boundaries result={result} futilityLeftOut={futilityLeftOut} />
      <Curve result={result} />
      <Assumptions items={result.assumptions} />
    </>
  );
}

export default function ComparisonPlan({ saved = null }) {
  // A saved plan opened again (?saved=) starts the form with its own inputs.
  const [start] = useState(() => (saved ? comparisonForm(saved.inputs) : {}));
  const [kind, setKind] = useState(start.kind ?? "rate_ratio");
  const [rrSolve, setRrSolve] = useState(start.rrSolve ?? "exposure");
  const [lrSolve, setLrSolve] = useState(start.lrSolve ?? "sample_size");
  const [failuresBefore, setFailuresBefore] = useState(start.failuresBefore ?? "40");
  const [exposureBefore, setExposureBefore] = useState(start.exposureBefore ?? "100000");
  const [exposureAfter, setExposureAfter] = useState(start.exposureAfter ?? "50000");
  const [drop, setDrop] = useState(start.drop ?? "50");
  const [hrDrop, setHrDrop] = useState(start.hrDrop ?? "40");
  const [eventPct, setEventPct] = useState(start.eventPct ?? "50");
  const [perGroup, setPerGroup] = useState(start.perGroup ?? "100");
  // New units per old unit (2 for a 2:1 study); 1 is equal groups.
  const [ratio, setRatio] = useState(start.ratio ?? "1");
  const [power, setPower] = useState(start.power ?? "80");
  // 90%, as every other test plan and interval in the app (backend/levels.py); editable.
  const [confidence, setConfidence] = useState(start.confidence ?? "90");
  const [oneSided, setOneSided] = useState(start.oneSided ?? false);
  const [unit, setUnit] = useState(start.unit ?? "hours");
  // Group-sequential (side by side, units needed): looks at the failures as they come in.
  const [looks, setLooks] = useState(start.looks ?? "1");
  const [boundary, setBoundary] = useState(start.boundary ?? "obrien_fleming");
  const [futility, setFutility] = useState(start.futility ?? false);
  // Futility ticked but the test two-sided: the plan has no futility boundary, and its result says so.
  const [futilityLeftOut, setFutilityLeftOut] = useState(false);
  const { result, inputs, error, loading, run } = usePlan("comparison", saved);
  const rate = kind === "rate_ratio";
  const solve = rate ? rrSolve : lrSolve;
  const canLook = !rate && solve === "sample_size";
  const nLooks = canLook ? Number(looks) : 1;
  const sequential = Number.isInteger(nLooks) && nLooks > 1;

  const pcts = readPercents("comparison", { power, confidence, drop: rate ? drop : hrDrop, eventPct }, [
    "confidence", ...(solve !== "power" ? ["power"] : []),
    ...(rate ? (solve !== "detectable" ? ["drop"] : []) : ["drop", "eventPct"]),
  ]);
  const f = pcts.fractions;
  const request = () => {
    const body = { kind, solve_for: solve, power: solve !== "power" ? f.power : null, confidence: f.confidence, one_sided: oneSided };
    if (rate) {
      Object.assign(body, { failures_before: num(failuresBefore), exposure_before: num(exposureBefore),
        unit: unit.trim() || null });
      if (solve !== "exposure") body.exposure_after = num(exposureAfter);
      if (solve !== "detectable") body.rate_ratio = f.drop == null ? null : 1 - f.drop;
    } else {
      Object.assign(body, { hazard_ratio: f.drop == null ? null : 1 - f.drop,
        event_probability: f.eventPct });
      if (solve === "power") body.units_per_group = num(perGroup);
      if (given(ratio) && Number(ratio) !== 1) body.allocation_ratio = num(ratio);
      // Anything but 1 goes to the server, which says what's wrong with it (2.5, 11).
      if (canLook && given(looks) && Number(looks) !== 1) body.looks = num(looks);
      if (sequential) Object.assign(body, { boundary, futility: oneSided && futility });
    }
    return body;
  };
  const compute = () => {
    setFutilityLeftOut(!rate && sequential && futility && !oneSided);
    run(request());
  };
  const stale = !!result && !samePlan(request(), inputs);

  return (
    <div className="strategy-tool">
      <p className="tp-explain text-muted">
        After a change (a new design, a new supplier, a new maintenance procedure) you want to know whether it
        really reduced failures, or whether the drop is luck. That takes enough operating time, or enough failures,
        for the difference to stand out from chance. Plan it before you start, so you know how long to wait before
        judging.
      </p>
      <div className="strategy-form">
        <div className="demo-toggles stack gap-4">
          <SegmentedControl
            label="Comparison"
            showLabel
            value={kind}
            onChange={setKind}
            options={[
              { value: "rate_ratio", label: "Before and after a change (one fleet)" },
              { value: "logrank", label: "Old and new side by side (two groups)" },
            ]}
          />
          {rate ? (
            <SegmentedControl
              label="Solve for"
              showLabel
              value={rrSolve}
              onChange={setRrSolve}
              options={[
                { value: "exposure", label: "Operating time needed" },
                { value: "detectable", label: "Smallest detectable change" },
                { value: "power", label: "Chance of detecting" },
              ]}
            />
          ) : (
            <SegmentedControl
              label="Solve for"
              showLabel
              value={lrSolve}
              onChange={setLrSolve}
              options={[
                { value: "sample_size", label: "Units needed" },
                { value: "power", label: "Chance of detecting" },
              ]}
            />
          )}
        </div>
        <div className="strategy-costs">
          {rate ? (
            <>
              <Field label="Failures before the change" value={failuresBefore} onChange={setFailuresBefore} min="1" step="1" />
              <Field label="Operating time before" value={exposureBefore} onChange={setExposureBefore} min="0" />
              {solve !== "exposure" && (
                <Field label="Operating time after" value={exposureAfter} onChange={setExposureAfter} min="0" />
              )}
              {solve !== "detectable" && (
                <PercentField label="Drop in failure rate to detect" value={drop} onChange={setDrop} check={pcts.checks.drop} />
              )}
              <Field label="Unit" type="text" value={unit} onChange={setUnit} placeholder="e.g. hours" />
            </>
          ) : (
            <>
              <PercentField label="Drop in failure rate to detect" value={hrDrop} onChange={setHrDrop} check={pcts.checks.drop} />
              <PercentField label="Share of units failing during the study" value={eventPct} onChange={setEventPct} check={pcts.checks.eventPct} />
              <Field label="New units per old unit" value={ratio} onChange={setRatio} min="0" />
              {solve === "power" && (
                <Field label={Number(ratio) === 1 || !given(ratio) ? "Units in each group" : "Old units"}
                       value={perGroup} onChange={setPerGroup} min="2" step="1" />
              )}
              {canLook && (
                <Field label="Looks at the failures" value={looks} onChange={setLooks} min="1" max="10" step="1" />
              )}
            </>
          )}
          {solve !== "power" && <PercentField label="Power" value={power} onChange={setPower} check={pcts.checks.power} />}
          <PercentField label="Confidence" value={confidence} onChange={setConfidence} check={pcts.checks.confidence}
                        hint={oneSided ? "One-sided: a false finding of an improvement is 100% − this"
                          : "Two-sided: 100% − this, split between a false rise and a false drop"} />
          <Checkbox className="tp-check" checked={oneSided} onChange={(e) => setOneSided(e.target.checked)}
                    label="Only looking for an improvement" />
        </div>
        {sequential && (
          <div className="demo-toggles stack gap-4">
            <SegmentedControl
              label="Stopping boundary"
              showLabel
              value={boundary}
              onChange={setBoundary}
              options={[
                { value: "obrien_fleming", label: "O'Brien-Fleming type (strict early)" },
                { value: "pocock", label: "Pocock type (even)" },
              ]}
            />
            <div>
              {/* Kept as ticked when the test turns two-sided: greyed, with why, and back when it's one-sided. */}
              <Checkbox className="tp-check" checked={futility} disabled={!oneSided}
                        onChange={(e) => setFutility(e.target.checked)}
                        label="Also stop early for futility" />
              {!oneSided && <Reason under>Needs a one-sided test: tick Only looking for an improvement</Reason>}
            </div>
          </div>
        )}
        <p className="text-muted">
          Power is the chance the test detects the change if it is real; 80% is usual. Operating time is the
          fleet&apos;s total: ten units for 100 hours is 1,000 hours.
          {!rate && " New units per old unit: 1 is equal groups; 2 puts two new units in the study for each old one."}
          {canLook && " Looks at the failures: the number of analyses, including the final one. 1 is a single analysis at the end; 2 to 10 look as the failures come in, at equal shares of them, and can stop early (two looks part-way and the final one is 3)."}
        </p>
        <RunButton onClick={compute} busy={loading} stale={stale} disabled={!pcts.ready} />
      </div>

      {error && <Callout tone="danger">{error}</Callout>}
      {result && (
        <PlanAnswerFor stale={stale}>
          <ComparisonResult result={result} inputs={inputs} futilityLeftOut={futilityLeftOut}
                            actions={(
                              <div className="row tp-actions">
                                <SaveAnalysisButton key={JSON.stringify(inputs)} kind="comparison_test" inputs={inputs}
                                                    defaultName={comparisonName(inputs)} />
                              </div>
                            )} />
        </PlanAnswerFor>
      )}
    </div>
  );
}
