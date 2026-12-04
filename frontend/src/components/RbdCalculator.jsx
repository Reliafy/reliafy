import { needsUsageRate } from "../unitConvert.js";
import Fold from "./ui/Fold.jsx";
import { useEffect, useMemo, useRef, useState } from "react";
import { urlAsk } from "../urlAsks.js";
import { Link } from "react-router-dom";
import Plot from "./Plot.jsx";
import { COLORWAY, DATA_INK, MUTED, bandPair, fitLine, pointMarker, referenceShape } from "../plotTheme.js";
import { analyzeRbd, cancelRbdJob, getActiveRbdJob, getRbdJob, validateRbd } from "../api.js";
import { hasSubsystems, placeholderNote } from "../rbdPlaceholders.js";
import { missionOnly } from "../rbdMission.js";
import { CANCELLED_TEXT, createRunGuard } from "../jobCancel.js";
import ValidationPanel from "./RbdValidation.jsx";
import { graphSignature, resultIsStale } from "../rbdSignature.js";
import RbdEmptyState from "./RbdEmptyState.jsx";
import { diagramGap } from "../rbdReadiness.js";
import CovariatesModal from "./CovariatesModal.jsx";
import { covariateWords } from "../rbdTvc.js";
import BoundCovariatesModal from "./BoundCovariatesModal.jsx";
import { boundNodes } from "../covariate.js";
import { getBoundBlocks, getRbdAgesNow } from "../api.js";
import { prefillAges, takenAsNew } from "../rbdAgesNow.js";
import { BandControls, BandInterval, BandNote, BandTargets, bandTraces, hasBand } from "./RbdBand.jsx";
import AvailabilityCompare from "./AvailabilityCompare.jsx";
import RbdCompareDesigns from "./RbdCompareDesigns.jsx";
import AvailabilityCosts, { DowntimeSplit, PlanEffect } from "./AvailabilityCosts.jsx";
import AvailabilityPolicies, { SafetyNotes } from "./AvailabilityPolicies.jsx";
import RbdSafetyShares from "./RbdSafetyShares.jsx";
import RbdPfdChart from "./RbdPfdChart.jsx";
import { availabilityPct, downPct, HIGH_AVAILABILITY, pctAt, pctDigits, precisionNote } from "./availabilityPrecision.js";
import MethodTag from "./MethodTag.jsx";
import RbdNextFailure, { meanResidualLife } from "./RbdNextFailure.jsx";
import RbdProduction from "./RbdProduction.jsx";
import WhatToImprove from "./WhatToImprove.jsx";
import RbdRunsQuote from "./RbdRunsQuote.jsx";
import { jobStatusLine, runsPath } from "../rbdRuns.js";
import { unitInText } from "./unitText.js";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import Chip from "./ui/Chip.jsx";
import { ResultDetails } from "./ui/ResultSummary.jsx";
import { expectedTitle, formatBound, formatChanceSig, formatCount, formatExpected, formatNumber, formatPercent, formatPercentDecimals, formatTarget, roundSig } from "../format.js";
import { AT_TIME_NOTE, atTimeLabel } from "../rbdAtTime.js";
import { formatDate } from "../dates.js";
import { hoursPerUnit } from "./rbdModelText.js";
import { RBD_EVALUATE_AT_EVENT } from "../rbdBuilderOps.js";
import { answerAtTime, bandDefault, blockCounts, boundsStatement, formatProbability, formatReliability, importanceHeading, importanceOutOfDate, lifeBoundSentence, reliabilityBoundOf, reliabilityRow, reliabilitySentence, failureSentence, timeInWords, upDownSplit } from "../rbdCalcText.js";
import { VoteFix } from "./RbdValidation.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import { importanceRows } from "../rbdImportance.js";
import ProTag from "./ProTag.jsx";
import PercentField from "./PercentField.jsx";
import { readPercents } from "../percentForms.js";
import { Checkbox, Select, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import CovariateMethod from "./CovariateMethod.jsx";
import { heldSaidBeside } from "../covariateMethod.js";
import { intervalWords } from "../levels.js";
import Callout from "./ui/Callout.jsx";
import ProPrompt, { ProLink } from "./ui/ProPrompt.jsx";
import Reason from "./ui/Reason.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";

import Card from "./ui/Card.jsx";
// Linear interpolation of y at xq on the (x, y) grid (null y = gap).
function interp(x, y, xq) {
  if (!x || !y || xq < x[0] || xq > x[x.length - 1]) return null;
  for (let i = 1; i < x.length; i++) {
    if (xq <= x[i]) {
      const y0 = y[i - 1];
      const y1 = y[i];
      if (y0 == null || y1 == null) return null;
      const x0 = x[i - 1];
      const x1 = x[i];
      const f = x1 === x0 ? 0 : (xq - x0) / (x1 - x0);
      return y0 + f * (y1 - y0);
    }
  }
  return null;
}

// Importance measures to three significant figures ("∞" where a block's worth is
// unbounded); times and lives to four (formatNumber's sig).
const fmtImp = (v) => (v === Infinity ? "∞" : formatNumber(v, { sig: 3 }));

const FUNCS = [
  { id: "sf", label: "Reliability, R(t)" },
  { id: "ff", label: "Unreliability, F(t)" },
];
// The system is the accent; its blocks take the next series colours.
const NODE_COLORS = COLORWAY.slice(1);



// The design life at R = 90% and the B10 life are the same number.
export function designLifeIsB10(result) {
  const dl = result?.design_life;
  return !!dl && dl.time != null && result.blife?.b10 != null && Math.abs(dl.target - 0.9) < 1e-9;
}

// The design life (#173): "R ≥ 90% until 4,200 hours (at least 3,800 hours, 90% one-sided)" —
// from new, for a further time past a survived age, or from now.
export function DesignLife({ result }) {
  const dl = result.design_life;
  if (!dl) return null;
  // At 90% the design life is the B10 life (both solved exactly): the B10
  // card says it, so it isn't shown twice.
  if (designLifeIsB10(result)) return null;
  const unit = result.unit ? ` ${unitInText(result.unit)}` : "";
  const iv = result.band?.design_life;
  const level = result.band?.level;
  const lead = dl.from === "now" ? "for the next" : dl.from === "age" ? "for a further" : "until";
  return (
    <div className="rbd-design-life" role="status">
      <span className="rbd-design-life-name">Design life</span>
      {dl.time != null ? (
        <>
          <span>
            R ≥ {formatTarget(dl.target)} {lead}{" "}
            <b className="rbd-design-life-value">{formatNumber(dl.time, { sig: 4 })}</b>
            {unit}
          </span>
          {iv && level && lifeBoundSentence(iv, level, result.unit) && (
            <span className="text-muted" title="One-sided lower bound from the fitted blocks' parameter uncertainty: at least this long, at this confidence">
              {lifeBoundSentence(iv, level, result.unit)}
            </span>
          )}
        </>
      ) : (
        <span>{dl.message}</span>
      )}
    </div>
  );
}

// The answer at the time the user asked about (Evaluate at t), first: the
// system's reliability over that time and its failure probability in words,
// read off the same curve as the R(t) figure below.
// A schedule's "held at the edge of the model's data" warning, already said beside the answer
// (covariate_schedules): not repeated above it (it stays in Details).
function heldBesideAnswer(w, result) {
  return heldSaidBeside(w, result.covariate_schedules);
}

function AnswerAtTime({ result, t, now, survived }) {
  if (t == null || t === "") return null;
  const r = interp(result.time, result.system.sf, Number(t));
  const a = answerAtTime({ r, t, unit: result.unit, now, survived });
  if (!a) return null;
  // The stated chance of surviving gets its one-sided lower bound (the app's rule: the complement of
  // a chance of failing); the failure probability the matching upper one. The band drawn stays two-sided.
  const band = result.band;
  const bound = hasBand(band) ? reliabilityBoundOf(band, (ys) => interp(result.time, ys, Number(t))) : null;
  // A per-demand fit's one-sided bound carried through (rbd_one_shot): its own line.
  const shot = result.one_shot_bound;
  const shotLow = shot?.sf_lower ? interp(result.time, shot.sf_lower, Number(t)) : null;
  return (
    <div className="rbd-answer" role="status">
      <span className="rbd-answer-name">{result.kind === "first_failure" ? `Chance of no stoppage over ${a.over}` : `Reliability over ${a.over}`}</span>
      <span>
        <b className="rbd-answer-value">{a.reliability}</b>
        {bound && <span className="text-muted"> {reliabilitySentence(bound)}</span>}
      </span>
      <span className="rbd-answer-words">
        {a.failure}
        {/* The failure probability's bound too, from the same draws (the upper side). */}
        {bound && 1 - bound.value >= 1e-6 && <span className="text-muted"> Its bound {failureSentence(bound)}.</span>}
      </span>
      {/* A block on a covariate schedule: how the changing value is applied (proportional hazards and
          cumulative wear give different answers) and what is held at the fitted range, by the number. */}
      <CovariateMethod schedules={result.covariate_schedules} className="rbd-answer-words" />
      {shotLow != null && (
        <span className="rbd-answer-words" title={shot.note}>
          With the tests behind {shot.blocks.join(", ")} (the other blocks at their point values):{" "}
          <b>{formatBound(r, { lower: shotLow }, { side: "lower", level: shot.level || 0.9, form: "sentence", fmt: formatReliability })}</b>.
        </span>
      )}
    </div>
  );
}

// The importance columns in words, under the table: on a phone there is no
// hover to read the headers' titles.
function ImportanceHelp({ structural }) {
  return (
    <Fold className="rbd-imp-help" title="What these columns mean">
      <dl className="text-muted sm">
        <dt>Birnbaum</dt>
        <dd>How much the system's reliability moves with this block's. The highest is where an improvement counts most.</dd>
        <dt>Fussell-Vesely</dt>
        <dd>The share of the system's failure probability that involves this block failing.</dd>
        <dt>Risk achievement</dt>
        <dd>How many times more likely the system is to fail if this block has failed (1 means no change). A block
          every path needs scores 1 ÷ the system's failure probability, the most any block can: at 90% reliability
          that is 1 ÷ 0.1 = 10, so several blocks showing exactly 10 is expected, not a cap.</dd>
        <dt>Risk reduction</dt>
        <dd>How many times less likely the system is to fail if this block never failed.</dd>
        <dt>Criticality</dt>
        <dd>The share of system failures this block accounts for.</dd>
        <dt>Improvement potential</dt>
        <dd>How much the system's reliability would rise if this block never failed. To choose what to improve
          first, read it at the time that matters to you (a mission or a service life): the ranking can change
          with time. With no time typed, the table opens at the design life (where the system reliability falls
          to 90%), the one time every diagram has.</dd>
        {structural && (
          <>
            <dt>Structural</dt>
            <dd>From the wiring alone, how often this block decides whether the system works. Needs no failure data.</dd>
          </>
        )}
      </dl>
    </Fold>
  );
}

// "As of now", said in words beside the box: tick it to give each block its
// state today (its age, or that it has failed) and run the results from now
// rather than from new.
const AS_OF_HINT = "Start from today: give each block its age now (or mark it failed), and the results run from now instead of from new.";
function AsOfToggle({ checked, onChange }) {
  return (
    <Checkbox className="rbd-asof-toggle" title={AS_OF_HINT} checked={checked} onChange={(e) => onChange(e.target.checked)}
              label={<span>As of now <small className="rbd-asof-sub text-muted xs">from today's ages</small></span>} />
  );
}

// What "as of now" assumed (#173): the failed and running blocks, and the
// system's reliability now.
function AsOfNote({ result, idToLabel }) {
  const unit = result.unit ? ` ${unitInText(result.unit)}` : "";
  const parts = Object.entries(result.current_state || {}).map(([id, st]) =>
    st.failed ? `${idToLabel[id] || id} failed`
      : st.down ? `${idToLabel[id] || id} down, ${formatNumber(st.since, { sig: 4 })}${unit} into its repair`
      : st.level != null ? `${idToLabel[id] || id} at its measured wear of ${st.level}`
        : `${idToLabel[id] || id} running ${formatNumber(st.age, { sig: 4 })}${unit}`
  );
  const failed = parts.length > 0 && result.reliability_now === 0;
  const asNew = takenAsNew(result);
  return (
    <Card size="inner" pad="sm" className={"rbd-asof-note" + (failed ? " is-failed" : "")} role="status">
      <b>As of now:</b> {parts.length ? `${parts.join(" · ")}.` : "every block taken as new."}{" "}
      {parts.length > 0 && asNew.length > 0 && <>Taken as new (no age given): {asNew.join(", ")}.{" "}</>}
      {!parts.length
        ? "No block has an age or a failure set, so these are the figures for new equipment. Set each block's age above (a diagram built from the tree reads them from what's fitted)."
        : failed
        ? (result.kind === "first_failure" ? "The system is down now: the blocks in repair leave no working path."
          : "The system has failed: the failed blocks leave no working path.")
        : `Curves, lives and importance run from now (system reliability now ${formatChanceSig(result.reliability_now ?? 1, { sig: 4 })}).`}
    </Card>
  );
}

// Condition-based blocks (one unit of a joint model, given its readings) run
// from their unit's age now, whatever the rest of the diagram does.
function JointAgesNote({ result }) {
  const blocks = (result.nodes || []).filter((n) => n.joint_age != null);
  if (!blocks.length) return null;
  const unit = result.unit ? ` ${unitInText(result.unit)}` : "";
  return (
    <p className="text-muted rbd-joint-note" role="note">
      Condition and life {blocks.length === 1 ? "block" : "blocks"}{" "}
      {blocks.map((b) => `${b.label} (runs from age ${formatNumber(b.joint_age, { sig: 4 })}${unit})`).join(", ")}:{" "}
      {blocks.length === 1 ? "its" : "their"} reliability is from now, given {blocks.length === 1 ? "its" : "their"} readings.
    </p>
  );
}

// A repairable diagram's Reliability view: how the time to the first failure was worked out (exact,
// free; or simulated, Pro, with the free quick run's note), in words, beside the answer.
function FirstFailureMethod({ result }) {
  const ff = result.first_failure;
  if (!ff) return null;
  const sim = result.simulation;
  return (
    <p className="rbd-bounds-note text-muted sm" role="note">
      <MethodTag method={ff.exact ? "exact" : "simulated"} /> {ff.words}
      {sim && <> From {formatNumber(sim.n_simulations)} histories{sim.quick ? ": a quick estimate" : ""}.</>}
      {sim && sim.mean != null && sim.mean_lower != null && sim.mean_upper != null && (
        <> Mean {sim.mean_is_lower_bound ? "at least " : ""}{formatBound(sim.mean, { lower: sim.mean_lower, upper: sim.mean_upper },
          { level: sim.confidence || 0.9, unit: result.unit ? unitInText(result.unit) : "", form: "sentence", fmt: (n) => formatNumber(n, { sig: 4 }) })}, from the sampling.</>
      )}
      {ff.why_simulated && <> No exact route: {ff.why_simulated}</>}
      {sim?.quick && <> <ProLink>Pro runs the full simulation</ProLink> for a tighter estimate.</>}
    </p>
  );
}

// Reliability results (non-repairable RBD): headline MTTF / B-lives, the
// system + per-node R(t)/F(t) curves, importance measures, and the structural
// path/cut sets. Also used by the public read-only view.
// ``bandAsked`` / ``bandReason``: whether the confidence band was on for this run, and why not
// (bandDefault), for the one statement on bounds every result carries. ``graphNodes``:
// the diagram's blocks, for the Blocks card's units. ``voteNodes`` / ``onFixVote``: the check's
// vote nodes and the builder's fix, for "Make it 1 of 2" beside a 2-of-2 warning.
export function Results({ result, t, tMax, conditionalAge = 0, name = null, onBandTargets = null, onRankAt = null, ranking = false,
                          bandAsked = null, bandReason = null, graphNodes = null, voteNodes = null, onFixVote = null }) {
  const x = result.time;
  const [active, setActive] = useState("sf");
  const unit = result.unit;
  const cond = conditionalAge > 0;
  // As of now (#173): the curves, MTTF and B-lives run from now.
  const now = !!result.current_state;
  const sLabel = `${conditionalAge}${unit ? ` ${unit}` : ""}`;
  // When conditioning, the x-axis is additional time beyond the survived age s.
  const tLabel = now
    ? `time from now${unit ? ` (${unit})` : ""}`
    : cond
    ? `additional time${unit ? ` (${unit})` : ""}`
    : unit
    ? `t (${unit})`
    : "t";
  const baseLabel = FUNCS.find((f) => f.id === active)?.label || active;
  const activeLabel = cond
    ? baseLabel.replace("R(t)", `R(t | ${sLabel})`).replace("F(t)", `F(t | ${sLabel})`)
    : baseLabel;

  const idToLabel = useMemo(
    () => Object.fromEntries((result.nodes || []).map((n) => [n.id, n.label])),
    [result.nodes]
  );

  const sysY = active === "sf" ? result.system.sf : result.system.ff;
  const sysAtT = t == null ? null : interp(x, sysY, Number(t));
  // Confidence band (#103), when asked for: shaded under the system curve.
  const band = result.band || null;
  // R(t)'s one-sided lower bound (F(t)'s upper one), the app's rule for a chance of surviving or failing.
  const boundAtT = hasBand(band) && t != null && t !== ""
    ? reliabilityBoundOf(band, (ys) => interp(x, ys, Number(t))) : null;

  // System curve plus a faint dotted curve per node.
  const traces = [
    ...bandTraces(band, x, active),
    fitLine({ x, y: sysY, line: { width: 2.5 }, name: "System", connectgaps: false }),
  ];
  (result.nodes || []).forEach((n, i) => {
    const y = active === "sf" ? n.sf : n.sf.map((v) => (v == null ? null : 1 - v));
    traces.push({
      x,
      y,
      mode: "lines",
      // Past the series colours, blocks are plain ink (colours aren't reused).
      line: { color: NODE_COLORS[i] || DATA_INK, width: 1.25, dash: "dot" },
      name: n.label,
      type: "scatter",
      connectgaps: false,
      opacity: 0.8,
    });
  });
  if (sysAtT != null) {
    traces.push({ ...pointMarker(), x: [Number(t)], y: [sysAtT] });
  }

  const layout = {
    height: 440,
    showlegend: true,
    xaxis: {
      title: { text: tLabel },
      range: [0, tMax != null ? Number(tMax) : x[x.length - 1]],
    },
    yaxis: { title: { text: activeLabel }, range: [0, 1.02] },
    shapes: t == null ? [] : [referenceShape({ x: Number(t), line: { dash: "dot" } })],
  };

  const importance = result.importance || {};
  const impNodes = Object.keys(importance.birnbaum || {});
  const impHead = importanceHeading(importance, unit);
  // The system's reliability at the time the importances are for.
  const impR = importance.time == null ? null : interp(x, result.system.sf, Number(importance.time));
  // The table is at one time; the Evaluate box may say another (a time
  // typed since, or the automatic half-window): say so, with the rerun.
  const impOff = importanceOutOfDate(importance.time, t);
  const tWords = impOff ? timeInWords(roundSig(Number(t), 4), unit) : null;
  // One statement on bounds, on every result: what they are, or why there are none.
  const bounds = bandAsked == null ? null : boundsStatement({ band, asked: bandAsked, reason: bandReason });
  const counts = blockCounts(result.nodes, graphNodes);

  return (
    <div className="calc">
      {result.ccf && result.ccf.groups?.length > 0 && (
        <Callout tone="warning" role={null} className="rbd-ccf-impact">
          <span>Common cause cuts system reliability at the design point from</span>{" "}
          <span className="drop">{formatPercentDecimals(result.ccf.reliability_without, { decimals: 1 })}</span>{" "}
          <span>to</span>{" "}
          <span className="drop">{formatPercentDecimals(result.ccf.reliability_with, { decimals: 1 })}</span>{" "}
          <span>
            ({result.ccf.groups.map((g) => (g.shocks
              ? `${g.members.join(" & ")} shocks once every ${formatNumber(1 / g.shocks.rate, { sig: 4 })}${unit ? ` ${unitInText(unit)}` : ""}`
              : `${g.members.join(" & ")} ${g.alpha?.length ? `α ${g.alpha.map((a) => formatNumber(a, { sig: 3 })).join(", ")}, so β ` : "β "}${formatPercent(g.beta)}`)).join("; ")}, at t={formatNumber(result.ccf.time, { sig: 4 })}{unit ? ` ${unitInText(unit)}` : ""})
          </span>
        </Callout>
      )}
      {(result.warnings || []).filter((w) => t == null || t === "" || !heldBesideAnswer(w, result)).map((w) => (
        <p className="text-muted" key={w}>⚠ {w} <VoteFix message={w} voteNodes={voteNodes} onFix={onFixVote} /></p>
      ))}
      {/* Blocks fitted in another unit of the diagram's kind, converted before the analysis. */}
      {(result.unit_conversions || []).map((c) => (
        <p className="text-muted" key={`${c.id}-${c.repair}`}>{c.note}</p>
      ))}
      {(now || result.as_of_all_new) && <AsOfNote result={result} idToLabel={idToLabel} />}
      <JointAgesNote result={result} />
      <AnswerAtTime result={result} t={t} now={now} survived={cond ? conditionalAge : 0} />
      {bounds && <p className={"rbd-bounds-note text-muted sm" + (bounds.bounds ? "" : " is-none")} role="note">{bounds.text}</p>}
      <FirstFailureMethod result={result} />
      <DesignLife result={result} />
      <div className="params">
        <div className="stat">
          <div className="value">{formatNumber(result.mttf, { sig: 4 })}</div>
          <div className="name">
            {result.kind === "first_failure" ? `Mean time to first failure${now ? " from now" : ""}`
              : now ? "Mean remaining life" : cond ? "Mean residual life" : "MTTF"}
            {unit ? ` (${unit})` : ""}
            {now && result.mean_residual_life && <> <MethodTag method={result.mean_residual_life.method} /></>}
          </div>
          <BandInterval band={band} interval={band?.mttf} life unit={unit} />
        </div>
        {result.blife && (
          <>
            <div className="stat">
              <div className="value">{formatNumber(result.blife.b10, { sig: 4 })}</div>
              <div className="name" title={`Time${now ? " from now" : ""} by which 10% of systems have failed: the design life at R = 90%`}>
                B10 life{now ? " from now" : ""}{unit ? ` (${unit})` : ""}
              </div>
              <BandInterval band={band} interval={band?.blife?.b10} life unit={unit} />
            </div>
            <div className="stat">
              <div className="value">{formatNumber(result.blife.b50, { sig: 4 })}</div>
              <div className="name" title={`Median system life${now ? " from now" : ""} (50% failed)`}>
                B50 life{now ? " from now" : ""}{unit ? ` (${unit})` : ""}
              </div>
              <BandInterval band={band} interval={band?.blife?.b50} life unit={unit} />
            </div>
          </>
        )}
        <div className="stat">
          <div className="value">{active === "sf" ? formatReliability(sysAtT) : formatNumber(sysAtT, { sig: 3 })}</div>
          <div className="name">
            {active === "sf" ? "R" : "F"}(t={t ?? "—"}
            {cond ? ` | ${sLabel}` : ""})
          </div>
          {boundAtT && <div className="rbd-band-iv text-muted xs" title="One-sided bound from the fitted blocks' parameter uncertainty: the cautious side">{reliabilityRow(boundAtT, active)}</div>}
        </div>
        <div className="stat" title="The blocks in the diagram (Input, Output and junctions aside); a Series or Parallel (n identical) block counts once, with its units below">
          <div className="value">{counts.blocks}</div>
          <div className="name">{counts.blocks === 1 ? "block" : "blocks"}</div>
          {counts.text && <div className="rbd-band-iv text-muted xs">{counts.text}</div>}
        </div>
      </div>

      <div className="calc-controls">
        <SegmentedControl
          label="Function"
          value={active}
          onChange={setActive}
          options={FUNCS.map((f) => ({ value: f.id, label: f.id === "sf" ? "R(t)" : "F(t)", title: f.label }))}
        />
      </div>

      <Plot data={traces} layout={layout} download={`${name || "System"} — ${activeLabel}`} />
      <BandNote band={band} />
      <BandTargets band={band} unit={unit} onChange={onBandTargets} />

      {impNodes.length > 0 && (
        <div className="rbd-importance">
          <div className="rbd-section-head">
            Importance at {impHead ? impHead.at : formatNumber(importance.time, { sig: 4 })}
            {impR != null && <span className="text-muted"> (system reliability {formatReliability(impR)} there)</span>}
          </div>
          {impHead && <p className="text-muted rbd-importance-why">{impHead.why.charAt(0).toUpperCase() + impHead.why.slice(1)}. The ranking can change with time.</p>}
          {impOff && (
            <div className="rbd-importance-stale" role="status">
              <span>
                <span aria-hidden="true">! </span>
                These are at {impHead ? impHead.at : formatNumber(importance.time, { sig: 4 })}, not at the {tWords} in Evaluate at t.
              </span>
              {onRankAt && (
                <button type="button" className="secondary sm" disabled={ranking} onClick={() => onRankAt(Number(t))}>
                  {ranking ? "Ranking…" : `Rank at ${tWords}`}
                </button>
              )}
            </div>
          )}
          {/* Scrolls sideways on a phone rather than widening the page,
              as the availability table already does. */}
          <ScrollCue className="rbd-avail-imp-scroll rbd-imp-names">
          <table className="table table-numbers">
            <thead>
              <tr>
                <th>Component</th>
                <th>Birnbaum <ColumnTip about="Birnbaum">Birnbaum importance — sensitivity of system reliability to this component</ColumnTip></th>
                <th>
                  Fussell-Vesely{importance.fussell_vesely_basis ? "*" : ""}
                <ColumnTip about="Fussell-Vesely">{`Fussell-Vesely — fraction of system unreliability this component contributes to${importance.fussell_vesely_basis ? ` (from ${importance.fussell_vesely_basis}; this diagram has too many cut sets to derive them all)` : ""}`}</ColumnTip></th>
                <th>Risk achievement <ColumnTip about="Risk achievement">Risk achievement worth (RAW) — how much worse the system gets if this component fails</ColumnTip></th>
                <th>Risk reduction <ColumnTip about="Risk reduction">Risk reduction worth (RRW) — how much better the system gets if this component were perfect</ColumnTip></th>
                <th>Criticality <ColumnTip about="Criticality">Criticality importance (failure-oriented) — the share of system failures this component accounts for</ColumnTip></th>
                <th>Improvement potential <ColumnTip about="Improvement potential">Improvement potential — gain available from perfecting this component</ColumnTip></th>
                {importance.structural && (
                  <th>Structural <ColumnTip about="Structural">Structural importance — from the diagram's structure alone, the share of the other components' working/failed states in which this one decides whether the system works. Needs no failure data.</ColumnTip></th>
                )}
              </tr>
            </thead>
            <tbody>
              {impNodes.map((id) => (
                <tr key={id}>
                  <td>{idToLabel[id] || id}</td>
                  <td>{fmtImp(importance.birnbaum?.[id])}</td>
                  <td>{fmtImp(importance.fussell_vesely?.[id])}</td>
                  <td>{fmtImp(importance.risk_achievement_worth?.[id])}</td>
                  <td>{fmtImp(importance.risk_reduction_worth?.[id])}</td>
                  {/* A share of the system's failures: a percent, as in the fault tree's table. */}
                  <td>{formatPercent(importance.criticality?.[id])}</td>
                  <td>{fmtImp(importance.improvement_potential?.[id])}</td>
                  {importance.structural && <td>{fmtImp(importance.structural[id])}</td>}
                </tr>
              ))}
            </tbody>
          </table>
          </ScrollCue>
          <ImportanceHelp structural={!!importance.structural} />
        </div>
      )}

      {result.structure && <div className="cluster items-stretch gap-8">
        <div className="rbd-set">
          <div className="rbd-section-head">
            Minimal path sets
            {result.structure.n_min_path_sets > result.structure.min_path_sets.length &&
              ` — shortest ${formatCount(result.structure.min_path_sets.length)} of ${formatCount(result.structure.n_min_path_sets)}`}
          </div>
          <ul>
            {result.structure.min_path_sets.map((s, i) => (
              <li key={i}>{s.join(" · ")}</li>
            ))}
          </ul>
        </div>
        <div className="rbd-set">
          <div className="rbd-section-head">
            Minimal cut sets
            {result.structure.cut_sets_complete === false &&
              ` — up to ${result.structure.cut_sets_max_order} blocks (too many to derive them all)`}
          </div>
          <ul>
            {result.structure.min_cut_sets.map((s, i) => (
              <li key={i}>{s.join(" · ")}</li>
            ))}
          </ul>
        </div>
      </div>}
    </div>
  );
}

// RBD calculator tab. Validation is performed on the Builder tab; this tab
// consumes the shared result (``validation`` + ``stale``) and only offers the
// reliability calculation once the diagram is valid (non-analytic nodes such
// as standby are solved by simulation).
// Availability results for a repairable RBD: the headline uptime, up/down-time
// figures, and each component's share of downtime (what drags uptime down).
// Also used by the public read-only view.

// Per-block importance columns for a repairable diagram. Birnbaum / share of
// downtime / RAW are exact, at the blocks' long-run availabilities; the two
// "drives" columns are observed in the availability simulation.
//
// "Share of downtime" is the failure-oriented criticality (Birnbaum × block
// unavailability ÷ system unavailability). RePyability's own
// criticality_importance is success-oriented (Birnbaum × availability ÷ system
// availability), which is exactly 1 for every series block, so it can't rank
// them — deliberately not shown here.
const IMP_COLS = [
  { key: "birnbaum", label: "Birnbaum", fmt: formatNumber,
    help: "How much system availability changes per unit change in this block's availability." },
  { key: "crit", label: "Share of downtime", fmt: (v) => formatPercent(v, { sig: 3 }),
    help: "Long-run share of system downtime caused by this block (failure-oriented criticality: Birnbaum × block unavailability ÷ system unavailability). Exact, at the long-run availabilities." },
  { key: "risk_achievement_worth", label: "RAW", fmt: formatNumber,
    help: "Risk achievement worth: how many times worse system unavailability gets while this block is down." },
  { key: "structural", label: "Structural", fmt: formatNumber,
    help: "From the diagram's structure alone: the share of the other blocks' up/down states in which this block decides whether the system is up. Needs no failure or repair data." },
  { key: "failure_criticality", label: "Drives trips", fmt: (v) => formatPercent(v, { sig: 3 }),
    help: "Share of simulated system failures this block's failure triggered." },
  { key: "restoration_criticality", label: "Drives restoration", fmt: (v) => formatPercent(v, { sig: 3 }),
    help: "Share of simulated system restorations this block's repair completed." },
];

// The columns only the simulation fills.
const SIM_COLS = new Set(["failure_criticality", "restoration_criticality"]);


function DowntimeBars({ rows, title, note }) {
  if (!rows?.length) return null;
  return (
    <div className="rbd-avail-nodes">
      <div className="ds-section-h">{title}</div>
      {rows.map((n) => (
        <div className="rbd-avail-bar" key={n.id}>
          <span className="rbd-avail-bar-label" title={n.label}>{n.label}</span>
          <span className="rbd-avail-bar-track">
            <span className="rbd-avail-bar-fill" style={{ width: `${Math.round((n.share || 0) * 100)}%` }} />
          </span>
          <span className="rbd-avail-bar-pct text-muted sm">{formatPercentDecimals(n.share || 0, { decimals: 1 })}</span>
        </div>
      ))}
      {note && <p className="text-muted m-0">{note}</p>}
    </div>
  );
}

// A y-range fitted to the curves given (#308): from zero, availability reads
// as a flat line at the top.
function availabilityRange(...curves) {
  const v = curves.flat().filter((y) => y != null && Number.isFinite(y));
  if (!v.length) return undefined;
  const lo = Math.min(...v);
  const hi = Math.max(...v);
  const pad = Math.max((hi - lo) * 0.12, 1e-5);
  return [Math.max(0, lo - pad), Math.min(1, hi) + pad];
}

// "95.12%", "99.97% (down 0.0314%)": an availability to about four significant
// figures, with the downtime above 99.9%; more decimals only when `spread` (a
// difference to show) needs them.
const pctOf = (v, spread = null) => {
  if (v == null || !Number.isFinite(v)) return "—";
  if (spread != null) return pctAt(v, Math.max(3, pctDigits(spread)));
  return v > HIGH_AVAILABILITY ? `${availabilityPct(v)} (down ${downPct(v)})` : availabilityPct(v);
};

// "2.8 h", "17 min": downtime in hours, small values in minutes.
function hoursText(h) {
  if (h == null || !Number.isFinite(h)) return null;
  if (h > 0 && h < 1) return `${formatNumber(h * 60, { sig: 2 })} min`;
  return `${formatNumber(h, { sig: 2 })} h`;
}

// The block with the largest share of system downtime (the failure-oriented
// criticality, exact at the long-run availabilities) — the one "weakest link"
// view kept (#313).
export function weakestLink(result) {
  let best = null;
  for (const [id, i] of Object.entries(result.importance || {})) {
    const share = i?.unavailability_criticality;
    if (share == null || !Number.isFinite(share) || share <= 0) continue;
    if (!best || share > best.share) best = { id, label: i.label || id, share };
  }
  if (best || result.has_simulation === false) return best;
  // No exact importance (a simulation-only diagram): the block with the
  // largest simulated share of downtime.
  for (const n of result.per_node || []) {
    const share = n?.share;
    if (share == null || !Number.isFinite(share) || share <= 0) continue;
    if (!best || share > best.share) best = { id: n.id, label: n.label || n.id, share, simulated: true };
  }
  return best;
}

// The answer card (#311): rows of label and value (no interpreting sentence),
// toned only by a method caveat or a target test, with an optional note and action. Built on ResultSummary's classes.
function AnswerCard({ tone = "neutral", rows = [], note, action, className = "" }) {
  const shown = rows.filter(Boolean);
  return (
    <section className={`result-summary rs-${tone} rbd-answer ${className}`} aria-label="Result">
      <div className="rs-answer">
        <div className="rbd-answer-body">
          {shown.length > 0 && (
            <dl className="rbd-answer-rows">
              {shown.map((r) => (
                <div key={r.label}>
                  <dt>{r.label}</dt>
                  <dd>{r.value}</dd>
                </div>
              ))}
            </dl>
          )}
          {note && <div className="text-muted sm mt-1">{note}</div>}
          {action}
        </div>
      </div>
    </section>
  );
}

// The SIL band a PFDavg falls in (low demand, IEC 61508): SIL n is
// [10^-(n+1), 10^-n).
const silLimit = (n) => 10 ** -n;

// A safety function's answer (#298, #311): PFDavg with its SIL, the target,
// the margin to the band limit and the risk reduction factor. Amber when the
// PFDavg leaves something out (#305); red when the target isn't met.
function SifAnswer({ safety }) {
  const met = safety.meets_target;
  const noTests = safety.proof_tests === "none";
  const ccfLeftOut = safety.common_cause_included === false || (safety.common_cause && !safety.common_cause.included);
  const optimistic = !!safety.sil_optimistic || noTests || ccfLeftOut;
  const chipTone = !safety.sil ? "danger" : optimistic || safety.sil === 1 ? "warning" : "success";
  const pfd = safety.pfd_avg;
  const hft = safety.fault_tolerance || null;
  const hasTarget = safety.target_sil != null;
  const tone = hasTarget && !met ? "bad" : optimistic ? "caveat" : hasTarget && met ? "good" : "neutral";
  // Margin to the target's limit, or (no target) to the achieved band's: the
  // PFDavg's, as worked out with it (#322); a result saved before says it here.
  const ref = safety.margin?.sil ?? (hasTarget ? safety.target_sil : safety.sil);
  const ratio = safety.margin ? safety.margin.ratio : ref && pfd != null ? pfd / silLimit(ref) : null;
  const margin = ratio == null
    ? null
    : ratio <= 1
    ? `${formatPercent(ratio)} of the SIL ${ref} limit (${formatNumber(silLimit(ref))})`
    : `${formatNumber(ratio, { sig: 2 })}× the SIL ${ref} limit (${formatNumber(silLimit(ref))})`;
  const rows = [
    {
      label: "PFDavg",
      value: (
        <span className="rbd-answer-big cluster inline-flex items-baseline">
          <b>{formatNumber(pfd)}</b>
          <Chip tone={chipTone} title={safety.sil_optimistic ? safety.sil_note : undefined}>
            {safety.sil ? `SIL ${safety.sil}` : "No SIL"}{safety.sil && optimistic ? " (optimistic)" : ""}
          </Chip>
        </span>
      ),
    },
    hasTarget && {
      label: "Target",
      value: <>SIL {safety.target_sil}: <b>{!met ? "not met" : optimistic ? "met, but optimistic" : "met"}</b></>,
    },
    margin && { label: "Margin", value: margin },
    pfd > 0 && { label: "Risk reduction", value: <>RRF <b>{formatNumber(1 / pfd)}</b></> },
    hft && { label: "Fault tolerance (HFT)", value: <HftValue hft={hft} /> },
  ];
  const note = (noTests || ccfLeftOut) && (
    <>
      {noTests && (
        <p>
          No block is proof-tested, so this PFDavg treats every failure as revealed and repaired at once. Give
          the blocks with hidden failures proof tests (double-click a block → Proof test).
        </p>
      )}
      {ccfLeftOut && (
        <p>
          Common cause is not included in this PFDavg, so it is optimistic by the groups&rsquo; contribution.
          {safety.common_cause?.note ? ` ${safety.common_cause.note}` : ""}
        </p>
      )}
    </>
  );
  return <AnswerCard tone={tone} rows={rows} note={note} className="rbd-sif-answer" />;
}

// Hardware fault tolerance (IEC 61508-2): how many dangerous failures each part
// of the function can take and still trip, read from the diagram (architecture
// only: no rates, no common cause). Safe failure fraction and the spurious trip
// rate need each block's safe and detected failure rates, which blocks don't
// take, so the line says so rather than leaving them out silently.
function HftValue({ hft }) {
  const n = (s) => `${s.hft}${s.at_least ? "+" : ""}`;
  return (
    <>
      <b>{n({ hft: hft.function, at_least: hft.at_least })}</b> for the function
      {hft.subsystems.length > 1 && (
        <span className="text-muted">
          {" "}({hft.subsystems.map((s) => `${s.blocks.join(" + ")}: ${n(s)}`).join(" · ")})
        </span>
      )}
      <div className="text-muted sm rbd-hft-note">
        Failures each part can take and still trip, from the diagram. Safe failure fraction and spurious trip
        rate need each block&rsquo;s safe and detected failure rates, which the blocks don&rsquo;t take yet.
      </div>
    </>
  );
}

// A simulated A(t) as drawn: a centred rolling mean over 5% of its
// horizon. A few hundred replications move A(t) in steps of a fraction of a
// percent, which read as noise; the mean over a short window is the curve.
// ``span`` is the window's length (null when the curve is too short to smooth).
const SMOOTH_FRAC = 0.05;
export function rollingMean(t, y, frac = SMOOTH_FRAC) {
  const n = t?.length || 0;
  if (n < 5 || y?.length !== n) return { y, span: null };
  const span = (t[n - 1] - t[0]) * frac;
  const half = span / 2;
  const out = new Array(n);
  let lo = 0;
  let hi = 0;
  let sum = 0;
  let cnt = 0;
  for (let i = 0; i < n; i++) {
    for (; hi < n && t[hi] <= t[i] + half; hi++) {
      if (y[hi] != null) { sum += y[hi]; cnt += 1; }
    }
    for (; t[lo] < t[i] - half; lo++) {
      if (y[lo] != null) { sum -= y[lo]; cnt -= 1; }
    }
    out[i] = cnt ? sum / cnt : null;
  }
  return { y: out, span };
}

// "smoothed over ≈ 260 hours"
function smoothedText(span, unit) {
  return span ? `smoothed over ≈ ${formatNumber(span, { sig: 2 })}${unit ? ` ${unitInText(unit)}` : ""}` : "";
}

// One chart (#311, #313): the exact A(t) with any simulation over the same
// window drawn on it — or, for a safety function, PFD(t) (RbdPfdChart).
function AvailabilityChart({ exact, steady, unit, sim = null, safety = null }) {
  const u = unit ? ` ${unitInText(unit)}` : "";
  const c = exact?.curve || {};
  if (!(c.t?.length > 1)) return null;
  const fromNow = exact.from === "now";
  const xTitle = unit ? `Time ${fromNow ? "from now" : "from new"} (${unit})` : "Time";
  // PFD(t) from the library's unavailability, on a log axis with the SIL bands (#322).
  if (safety) return <RbdPfdChart exact={exact} safety={safety} unit={unit} />;
  // The simulation over the same window, smoothed; the exact line as it is.
  const simY = sim ? rollingMean(sim.curve.t, sim.curve.availability) : null;
  const traces = [
    ...(sim
      ? [{
          x: sim.curve.t, y: simY.y, mode: "lines", type: "scatter",
          line: { color: DATA_INK, width: 1 },
          name: `Simulated, ${smoothedText(simY.span, unit) || "as run"}`,
          hovertemplate: `t = %{x:,.4~g}${u}<br>Simulated A(t), smoothed = %{y:.5f}<extra></extra>`,
        }]
      : []),
    fitLine({
      x: c.t, y: c.availability, name: sim ? "Exact" : "A(t)",
      hovertemplate: `t = %{x:,.4~g}${u}<br>A(t) = %{y:.5f}<extra></extra>`,
    }),
  ];
  const shapes = steady != null ? [referenceShape({ y: steady })] : [];
  // The dashed line says what it is, at its right end.
  const annotations = steady != null
    ? [{ xref: "paper", x: 1, y: steady, xanchor: "right", yanchor: "bottom", showarrow: false,
         text: `Long run ${pctOf(steady)}`, font: { size: 12, color: MUTED } }]
    : [];
  return (
    <Plot
      data={traces}
      layout={{
        height: sim ? 320 : 280,
        xaxis: { title: { text: xTitle } },
        // Auto-scaled: availability moves in the third decimal place.
        yaxis: {
          title: { text: "Availability A(t)" }, tickformat: ".4~%",
          range: availabilityRange(c.availability, simY ? simY.y : [], steady != null ? [steady] : []),
        },
        shapes, annotations, showlegend: !!sim,
      }}
    />
  );
}

// The simulated A(t) (with its band) when there's no exact curve to draw it
// on: the curve and the band smoothed alike, and the axis says over how long.
function SimulatedChart({ curve, unit }) {
  if (!(curve?.t?.length > 1)) return null;
  const hasBand = curve.lower?.length === curve.t.length && curve.upper?.length === curve.t.length;
  const mid = rollingMean(curve.t, curve.availability);
  const lower = hasBand ? rollingMean(curve.t, curve.lower).y : null;
  const upper = hasBand ? rollingMean(curve.t, curve.upper).y : null;
  const how = smoothedText(mid.span, unit);
  const u = unit ? ` ${unitInText(unit)}` : "";
  return (
    <Plot
      data={[
        ...(hasBand ? bandPair(curve.t, lower, upper) : []),
        fitLine({
          x: curve.t, y: mid.y, name: "Simulated",
          hovertemplate: `t = %{x:,.4~g}${u}<br>Simulated A(t)${how ? ", smoothed" : ""} = %{y:.5f}<extra></extra>`,
        }),
      ]}
      layout={{
        height: 300,
        xaxis: { title: { text: `${unit ? `Time (${unit})` : "Time"}${how ? ` · simulated A(t), ${how}` : ""}` } },
        // Auto-scaled, not from zero: availability moves in the third decimal
        // place. The (smoothed) band sets the scale too, so what's left of the
        // simulation's noise reads against its uncertainty.
        yaxis: { title: { text: "Availability" }, tickformat: ".4~%", range: availabilityRange(mid.y, lower || [], upper || []) },
        showlegend: false,
      }}
    />
  );
}

// The method, said once (#313): how the figures on the page were found.
function methodLine(result, exactOk, hasSim) {
  const exact = result.exact || {};
  const m = exact.method || {};
  const word = (r) => (r === "simulated" || r === "simulation" || r === "refused" ? "simulated" : r || null);
  const parts = [];
  const longRun = result.availability_basis === "simulation" ? "simulated" : word(result.long_run_method?.route) || "exact";
  parts.push(`long-run figures ${longRun === "numerical" ? "numerical" : longRun}`);
  if (exactOk) {
    const overTime = [m.curve, m.mission_availability, m.expected_failures, m.downtime].map(word).filter(Boolean);
    const same = overTime.every((r) => r === overTime[0]);
    if (overTime.length) {
      parts.push(same
        ? `A(t), expected failures and downtime ${overTime[0]}`
        : `A(t) ${word(m.curve) || "—"}, expected failures ${word(m.expected_failures) || "—"}, downtime ${word(m.downtime) || "—"}`);
    }
  }
  let tail = "";
  if (hasSim) {
    tail = ` The spread comes from ${result.n_simulations ? formatCount(result.n_simulations) : "the"} Monte-Carlo replications` +
      `${result.quick ? " (a quick estimate)" : ""}.`;
  } else if (!parts.some((p) => p.includes("simulated"))) {
    tail = " No simulation.";
  }
  const s = parts.join("; ");
  return `Method: ${s}.${tail}`;
}

// "Queued — 2 ahead of you, starts in about 40 s. Then about 15 s, up to
// 40 s." / "Running…" while a simulation job is in flight (#286's quote).
const jobStatusText = jobStatusLine;

// Poll intervals for a queued job: every 1.5 s, easing off to 6 s.
const POLL_FIRST_MS = 1500;
const POLL_MAX_MS = 6000;

// "~3 s" from a quick-run offer's seconds.
const quickSeconds = (offer) => (offer ? roundSig(Number(offer.seconds), 2) : 3);

// The way to run the simulation (Pro) — for a user without Pro, a
// free quick run (#147) a few times a day. While a simulation is queued or
// running on the calculation service (#146), its place in the queue.
// ``primary``: the simulation is this view's next step (no exact figures).
function SimulationActions({ canSimulate, onSimulate, simulating, graph, quick = null, capMessage = null,
                             onQuick = null, job = null, primary = false, tMax = null, currentState = null,
                             rbdId = null, onCancel = null }) {
  const [upgrade, setUpgrade] = useState(false);
  if (!onSimulate) return null;
  const canQuick = !canSimulate && !!onQuick && quick && quick.remaining_today > 0 && !capMessage;
  const seconds = quickSeconds(quick);
  return (
    <div className="rbd-sim-actions stack gap-1">
      {capMessage && !canSimulate && <p className="rbd-quick-cap">{capMessage}</p>}
      {!capMessage && !canSimulate && onQuick && quick && quick.remaining_today <= 0 && (
        <p className="rbd-quick-cap">
          You've used today's {quick.per_day} free quick simulations. They reset at 00:00 UTC.
        </p>
      )}
      {job ? (
        <div className="rbd-upgrade-actions">
          <p className="rbd-job-status text-muted sm" role="status" aria-live="polite">{jobStatusText(job)}</p>
          {onCancel && (
            <button type="button" className="secondary" onClick={onCancel}>
              Cancel
            </button>
          )}
        </div>
      ) : (
        <div className="rbd-upgrade-actions">
          {canQuick && (
            <button type="button" className={primary ? "" : "secondary"} onClick={onQuick} disabled={simulating}>
              {simulating ? "Simulating…" : `Run quick simulation (free, ~${seconds} s)`}
            </button>
          )}
          <button
            type="button"
            className={canSimulate && primary ? "" : "secondary"}
            disabled={simulating}
            onClick={() => (canSimulate ? onSimulate() : setUpgrade(true))}
          >
            {simulating && canSimulate ? "Simulating…" : canSimulate ? "Run simulation" : <>Run full simulation<ProTag always /></>}
          </button>
          {canSimulate && !simulating && (
            <RbdRunsQuote graph={graph} tMax={tMax} currentState={currentState} rbdId={rbdId} />
          )}
          {canQuick && (
            <span className="text-muted sm">{quick.remaining_today} of {quick.per_day} free runs left today</span>
          )}
        </div>
      )}
      {upgrade && !canSimulate && <AvailabilityUpgrade graph={graph} />}
    </div>
  );
}

// "Quick estimate": a free, time-capped simulation's result (#147).
function QuickTag() {
  return (
    <Chip tone="warning" style={{ marginLeft: 8 }} title="A free, time-capped simulation: fewer replications than a full run">
      Quick estimate
    </Chip>
  );
}

// "1 year", "5 years", "730 hours": the window, in words.
function windowWords(window, unit, label = null) {
  if (label) return label.replace(/^1 /, "");
  const hpu = hoursPerUnit(unit);
  if (hpu) {
    const years = (window * hpu) / 8760;
    if (years >= 1) return `${formatNumber(years, { sig: 2 })} year${years === 1 ? "" : "s"}`;
  }
  return `${formatNumber(window)}${unit ? ` ${unitInText(unit)}` : ""}`;
}

// "Availability at a time": the answer to the time the user typed, in words first. Point
// availability A(t) is the chance the system is up at that moment; the average over 0 to t and
// the failures and downtime by t come with it. Exact (RePyability, no simulation), so there is no
// sampling range; the models are taken as given.
function AtTimeAnswer({ at, unit, fromNow }) {
  const u = unit ? ` ${unitInText(unit)}` : "";
  if (at.status !== "ok") {
    return <AnswerCard tone="caveat" note={at.message} />;
  }
  return (
    <>
      {at.rows.map((r) => (
        <AnswerCard
          key={r.t}
          className="rbd-at-time"
          rows={[
            { label: atTimeLabel(r, unit ? unitInText(unit) : "", fromNow), value: <b>{pctOf(r.availability)}</b> },
            r.no_stoppage != null && {
              label: `No stoppage by ${formatNumber(r.t, { sig: 4 })}${u}`,
              value: <><b>{pctOf(r.no_stoppage)}</b> chance of no system failure</>,
            },
            r.mission_availability != null && {
              label: `Average over 0 to ${formatNumber(r.t, { sig: 4 })}${u}`,
              value: <b>{pctOf(r.mission_availability)}</b>,
            },
            r.expected_failures != null && {
              label: `Failures by ${formatNumber(r.t, { sig: 4 })}${u}`,
              value: <><b title={expectedTitle(r.expected_failures)}>{formatExpected(r.expected_failures)}</b> expected</>,
            },
            r.downtime != null && {
              label: `Downtime by ${formatNumber(r.t, { sig: 4 })}${u}`,
              value: <><b>{formatNumber(r.downtime, { sig: 3 })}{u}</b> expected</>,
            },
          ]}
          note={<p>{AT_TIME_NOTE}</p>}
        />
      ))}
    </>
  );
}

// Availability results for a repairable diagram, answer first (#311): the
// answer card (availability, weakest link, best improvement — or, for a safety
// function, PFDavg and its SIL), one chart, What to improve, then everything
// else folded under Details, with the method said once there.
// ``windowLabel``: the window the user chose ("1 year"), null for the long
// run; ``top``: What to improve's top lever ({lever, of}, {pending} while it
// works, null for none);
// ``improve`` and ``more`` are rendered after the chart and inside Details.
// Also used by the public read-only view.
// The blocks' start chances in words (rbd_start_chance on the server): "A 98%" and when they count.
export function startChanceText(sc) {
  const rows = (sc?.blocks || []).filter((b) => b.applies);
  if (!rows.length) return null;
  return {
    blocks: rows.map((b) => `${b.label} ${formatNumber(b.chance * 100, { sig: 4 })}%`).join(", "),
    rule: "counted once, at the start of the window: a block that fails to start goes straight into repair, and after a repair it\u2019s taken to start. The long-run figure doesn\u2019t change.",
  };
}

export function AvailabilityView({ result, unit, graph = null, onSimulate = null, onCompute = null, busy = null,
                                  onQuick = null, capMessage = null, job = null, windowLabel = null, top = null,
                                  improve = null, more = null, production = null, tMax = null, currentState = null,
                                  rbdId = null, onCancel = null, voteNodes = null, onFixVote = null }) {
  const u = unit ? ` ${unitInText(unit)}` : "";
  const hpu = hoursPerUnit(unit);
  // A result saved before #154 is a simulation result (no has_simulation flag).
  const hasSim = result.has_simulation !== false;
  const exact = result.exact || null;
  const exactOk = exact?.status === "ok";
  // No exact long-run value (a standby group with non-exponential repairs,
  // say): the headline is the simulated availability over the window.
  const simulatedOnly = result.availability_basis === "simulation";
  const steady = simulatedOnly ? null : result.steady_state_availability;
  const curve = hasSim ? result.curve : null;
  const basis = result.figures_basis || {};
  const basisNote = (k) =>
    basis[k] === "exact"
      ? "Exact steady-state value"
      : `Simulation estimate over ${formatNumber(result.t_simulation, { sig: 4 })}${u}`;
  // The exact A(t) over the simulated one, when both cover the same window from the same start.
  const sameWindow =
    exactOk && curve && Math.abs((exact.window || 0) - (result.t_simulation || 0)) <= 1e-9 * (exact.window || 1);
  const blocks = importanceRows(result);
  // The simulation's columns only when it ran; a column nothing fills is left out.
  const impCols = (hasSim ? IMP_COLS : IMP_COLS.filter((c) => !SIM_COLS.has(c.key)))
    .filter((c) => blocks.some((b) => b[c.key] != null));
  const simPer = hasSim ? result.per_node || [] : [];
  const fromNow = exact?.from === "now" || !!result.current_state;
  const needsSim = simulatedOnly && !hasSim;
  const safety = result.safety || null;
  const simulateProps = {
    canSimulate: !!result.can_simulate,
    onSimulate,
    simulating: busy === "simulate",
    graph,
    quick: result.simulation_status?.quick || null,
    capMessage,
    onQuick,
    job,
    onCancel,
    // The quote beside "Run simulation" and the run history (#286, #112).
    tMax,
    currentState,
    rbdId,
  };

  // The headline availability and what it's over.
  let a = null;
  let over = "";
  if (simulatedOnly) {
    a = hasSim ? result.precision?.window_availability ?? null : null;
    over = `over the simulated ${windowWords(result.t_simulation, unit)}`;
  } else if (windowLabel && exactOk && exact.mission_availability != null) {
    a = exact.mission_availability;
    over = `${fromNow ? "over the next" : "over the first"} ${windowWords(exact.window, unit, windowLabel)}`;
  } else {
    a = steady;
    over = "in the long run";
  }
  const downYear = a != null && hpu ? hoursText((1 - a) * 8760) : null;
  // A horizon was asked for and its figures are exact: failures, downtime and uptime go in the answer.
  const horizonOn = !simulatedOnly && !!windowLabel && exactOk && exact.mission_availability != null;
  const noStop = exact?.no_stoppage || null;
  // Blocks that may not start when the window starts (a generator 98% to start): counted once, at its start.
  const starts = startChanceText(exact?.start_chance || result.start_chance);
  // A simulated headline carries its range (the simulation's own interval), beside it, not only in Details.
  const prec = simulatedOnly && hasSim ? result.precision : null;
  const simRange = prec && prec.lower != null && prec.upper != null
    ? formatBound(null, { lower: prec.lower, upper: prec.upper }, { level: prec.confidence || 0.9, fmt: availabilityPct }) || null
    : null;

  const weakest = weakestLink(result);
  let best = null;
  if (top && top.lever) {
    const d = top.lever.effect?.availability;
    const base = top.of === "window" ? exact?.mission_availability : steady;
    if (d != null && Number.isFinite(d)) {
      const yearGain = hpu ? hoursText(Math.abs(d) * 8760) : null;
      best = (
        <>
          <b>{top.lever.block}</b>: {top.lever.change || top.lever.name}{" "}
          <span className="rbd-answer-gain text-muted">
            {d >= 0 ? "+" : "−"}{formatNumber(Math.abs(d) * 100, { sig: 2 })} pp
            {base != null && ` (${pctOf(base, d)} → ${pctOf(base + d, d)}${windowLabel && top.of !== "window" ? " in the long run" : ""})`}
            {yearGain && d > 0 && ` · −${yearGain} downtime/yr`}
          </span>
        </>
      );
    }
  }

  const caveats = [
    result.common_cause && !result.common_cause.included && result.common_cause.note
      && !(result.warnings || []).includes(result.common_cause.note) ? result.common_cause.note : null,
  ].filter(Boolean);

  const answer = safety ? (
    <SifAnswer safety={safety} />
  ) : needsSim ? (
    <AnswerCard
      tone="caveat"
      rows={[{ label: "Exact route", value: <>None for <b>{(result.long_run_method?.blocks || []).join(", ") || "its availability"}</b>: simulation only</> }]}
      note={result.long_run_method?.reason}
      action={<SimulationActions {...simulateProps} primary />}
    />
  ) : (
    <AnswerCard
      tone={caveats.length || result.quick ? "caveat" : "neutral"}
      rows={[
        {
          label: "Availability",
          value: (
            <span className="rbd-answer-big cluster inline-flex items-baseline">
              <b>{pctOf(a)}</b>
              <span className="text-muted sm">
                {over}{simRange && <> · {simRange}</>}{downYear && <> · ≈ {downYear} down per year</>}
              </span>
              {result.quick && <QuickTag />}
            </span>
          ),
        },
        // Out to the horizon: what the window holds besides its average (exact, so no range).
        horizonOn && exact.expected_failures != null && {
          label: `Failures ${over}`,
          value: <><b title={expectedTitle(exact.expected_failures)}>{formatExpected(exact.expected_failures)}</b> expected</>,
        },
        // The chance of no stoppage at all (#936): exact where the structure allows, else why only the simulation gives it.
        horizonOn && noStop?.status === "ok" && {
          label: `No stoppage ${over}`,
          value: (
            <>
              <b>{pctOf(noStop.value)}</b>
              <span className="text-muted sm"> chance the system doesn&rsquo;t fail at all{noStop.from === "now" ? ", from the blocks\u2019 states now" : ""}</span>
            </>
          ),
        },
        horizonOn && noStop && noStop.status !== "ok" && {
          label: `No stoppage ${over}`,
          value: <span className="text-muted">Only the simulation gives it here. {noStop.reason}</span>,
        },
        starts && {
          label: "Starts on demand",
          value: <>{starts.blocks}<span className="text-muted sm"> · {starts.rule}</span></>,
        },
        horizonOn && exact.downtime != null && {
          label: `Downtime ${over}`,
          value: (
            <>
              <b>{upDownSplit(exact.window, exact.downtime).down}{u}</b> down, <b>{upDownSplit(exact.window, exact.downtime).up}{u}</b> up
            </>
          ),
        },
        horizonOn && steady != null && {
          label: "In the long run",
          value: <><b>{pctOf(steady)}</b><span className="text-muted sm"> available once it has settled</span></>,
        },
        weakest && {
          label: "Weakest link",
          value: (
            <>
              <b>{weakest.label}</b> — {formatPercent(weakest.share)} of the system&rsquo;s
              {weakest.simulated ? " simulated" : ""} downtime
            </>
          ),
        },
        top?.pending
          ? { label: "Largest single gain", value: <span className="text-muted">Working it out…</span> }
          : best && { label: "Largest single gain", value: best },
      ]}
      note={caveats.length ? caveats.map((c) => <p key={c}>{c}</p>) : null}
    />
  );

  // The chart: exact (with any simulation over the same window), else the simulated curve.
  const chartOk = exactOk && exact.curve?.t?.length > 1;
  const pfdChart = safety && chartOk
    && (exact.common_cause_included !== false || safety.common_cause_included === false);
  let chart = null;
  if (chartOk) {
    chart = (
      <AvailabilityChart exact={exact} steady={steady} unit={unit} sim={sameWindow && !pfdChart ? { curve } : null}
                         safety={pfdChart ? safety : null} />
    );
  } else if (curve) chart = <SimulatedChart curve={curve} unit={unit} />;

  const pct3 = (v) => pctOf(v);
  const kpis = [
    !safety && !simulatedOnly && steady != null && windowLabel && { label: "Long-run availability", value: pctOf(steady) },
    safety && { label: simulatedOnly ? "Availability (window)" : "Long-run availability", value: pctOf(simulatedOnly ? a : steady) },
    { label: "Unavailability", value: pct3(simulatedOnly ? (a == null ? null : 1 - a) : result.unavailability), raw: simulatedOnly ? a : result.unavailability },
    { label: "Mean up time", value: `${formatNumber(result.mean_up_time)}${u}`, raw: result.mean_up_time, title: basisNote("mean_up_time") },
    { label: "Mean down time", value: `${formatNumber(result.mean_down_time)}${u}`, raw: result.mean_down_time, title: basisNote("mean_down_time") },
    { label: "Failure frequency", value: `${formatNumber(result.failure_frequency)}${unit ? ` /${unitInText(unit).replace(/s$/, "")}` : ""}`, raw: result.failure_frequency },
    hasSim && result.next_failure && { label: "Mean residual life", value: `${meanResidualLife(result.next_failure)}${u}` },
  ].filter((r) => r && (r.raw === undefined || r.raw != null));
  const span = exactOk ? `${formatNumber(exact.window)}${u}` : "";
  const windowKpis = exactOk ? [
    { label: `Mission availability (${fromNow ? "next" : "first"} ${span})`, value: pctOf(exact.mission_availability) },
    // A safety function's PFD over the window, the library's own unavailability (#322).
    safety && exact.mission_unavailability != null && {
      label: `Mean PFD (${fromNow ? "next" : "first"} ${span})`, value: formatNumber(exact.mission_unavailability),
    },
    fromNow && { label: "Lowest A(t)", value: pctOf(exact.availability_min) },
    noStop?.status === "ok" && { label: `Chance of no stoppage (${fromNow ? "next" : "first"} ${span})`, value: pctOf(noStop.value) },
    { label: "Expected failures", value: formatExpected(exact.expected_failures), title: expectedTitle(exact.expected_failures) },
    { label: "Expected outages", value: formatExpected(exact.expected_outages), title: expectedTitle(exact.expected_outages) },
    { label: "Expected downtime", value: `${formatNumber(exact.downtime)}${u}` },
    exact.cost && { label: "Expected cost", value: formatNumber(exact.cost.mean) },
  ].filter(Boolean) : [];
  const routes = Object.entries(exact?.routes || {});

  const tasksChanged = result.simulation_status?.tasks_changed || null;
  const atAnswer = !safety && !needsSim && exact?.at_times ? (
    <AtTimeAnswer at={exact.at_times} unit={unit} fromNow={fromNow} />
  ) : null;
  return (
    <div className="rbd-avail stack gap-4">
      {answer}
      {atAnswer}
      {/* The saved simulation used maintenance tasks (read from the tree) that have changed since:
          said, never rerun unasked. */}
      {tasksChanged?.length > 0 && (
        <Card className="note rbd-tasks-changed" role="status">
          <p className="m-0">
            <b>The saved simulation is out of date.</b> It was run before {tasksChanged.length === 1 ? "this task" : "these tasks"} in
            the tree changed: {tasksChanged.join(", ")}. The exact figures above use the tasks as they are now; run the
            simulation again for its figures.
          </p>
        </Card>
      )}
      {/* No exact figures over time: said once, by the answer card or the
          simulated chart, unless the exact ones are there to be asked for. */}
      {exact && (exact.status === "on_request" || (exact.status !== "ok" && exact.status !== "simulation_only" && !needsSim && exact.message)) && (
        <Card className="note rbd-exact-note" role="status">
          <p className="m-0">{exact.message}</p>
          {exact.status === "on_request" && onCompute && (
            <div className="rbd-upgrade-actions">
              <button type="button" onClick={onCompute} disabled={busy === "exact"}>
                {busy === "exact" ? "Computing…" : "Compute exact figures"}
              </button>
            </div>
          )}
        </Card>
      )}
      {/* Production availability (#122), for a diagram with capacities: a
          second answer, so it sits under the first. */}
      {production}
      {chart}
      {!needsSim && improve}
      {/* Compare with another design, in view rather than at the foot of Details. */}
      {more}

      <ResultDetails>
        {(kpis.length > 0 || windowKpis.length > 0) && <ResultDetailsRows rows={[...kpis, ...windowKpis]} />}
        {/* The method, said once (#313), with the figures it found. */}
        {!needsSim && <p className="rbd-details-p text-muted sm">{methodLine(result, exactOk, hasSim)}</p>}
        {((result.warnings || []).length > 0 || (result.unit_conversions || []).length > 0) && (
          <ul className="rbd-details-notes text-muted sm">
            {(result.warnings || []).map((w) => <li key={w}>{w} <VoteFix message={w} voteNodes={voteNodes} onFix={onFixVote} /></li>)}
            {/* Blocks fitted in another unit of the diagram's kind, converted before the analysis. */}
            {(result.unit_conversions || []).map((c) => <li key={`${c.id}-${c.repair}`}>{c.note}</li>)}
          </ul>
        )}
        {/* Common-cause groups (#226): in every figure here, or left out of them all and why. */}
        {result.common_cause?.included && (
          <p className="rbd-details-p text-muted sm">
            Includes the diagram's {result.common_cause.groups} common-cause
            group{result.common_cause.groups === 1 ? "" : "s"} in every figure
            {result.common_cause.frequency_left_out ? " but the exact failure frequency" : ""}
            {result.common_cause.availability_without_common_cause != null && (
              <> — without {result.common_cause.groups === 1 ? "it" : "them"} the long-run availability would
                be {pctOf(result.common_cause.availability_without_common_cause)}</>
            )}.
          </p>
        )}
        {/* #328: with proof tests that take time, only the exact failure frequency (and MUT/MDT) is left out. */}
        {result.common_cause?.included && result.common_cause.frequency_left_out && (
          <p className="rbd-details-p text-muted sm">
            {result.common_cause.frequency_left_out}
            {result.common_cause.importance_left_out ? ` ${result.common_cause.importance_left_out}` : ""}
          </p>
        )}
        {safety && !result.common_cause?.included && result.common_cause?.availability_with_common_cause != null && (
          <p className="rbd-details-p text-muted sm">
            {pctOf(result.common_cause.availability_with_common_cause)} with the common-cause groups (1 − PFDavg).
            The availability figures here leave them out.
          </p>
        )}
        {safety && <SafetyNotes safety={safety} />}
        {safety?.shares && <RbdSafetyShares shares={safety.shares} />}

        {blocks.length > 0 && impCols.length > 0 && (
          <div className="rbd-avail-imp">
            <div className="ds-section-h">Block importance</div>
            <ScrollCue className="rbd-avail-imp-scroll">
              <table className="table table-numbers">
                <thead>
                  <tr>
                    <th>Block</th>
                    {impCols.map((c) => (
                      <th key={c.key}>{c.label} <ColumnTip about={c.label}>{c.help}</ColumnTip></th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {blocks.map((b) => (
                    <tr key={b.id}>
                      <td>
                        {b.label}
                        {b.pinned && <span className="rbd-avail-pin">pinned {b.pinned}</span>}
                        {b.note && <span className="rbd-avail-pin">{b.note}</span>}
                      </td>
                      {impCols.map((c) => (
                        <td key={c.key}>{c.fmt(b[c.key])}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </ScrollCue>
            <ul className="rbd-avail-legend text-muted xs">
              {impCols.map((c) => (
                <li key={c.key}><b>{c.label}</b> — {c.help}</li>
              ))}
            </ul>
          </div>
        )}

        {exactOk && (
          <DowntimeBars
            rows={exact.per_node}
            title="Each block's own downtime over the window"
            note={
              "Each block's share of the blocks' own expected downtime. A redundant block can be down " +
              "without taking the system down: its share of the system's downtime is under Block importance."
            }
          />
        )}
        {!exactOk && <DowntimeBars rows={simPer} title="Simulated share of downtime" />}
        {exactOk && (
          <p className="rbd-details-p text-muted sm">
            Figures over time are computed {fromNow ? "from the blocks' states now" : "with every block new at the start"}
            {steady != null && chartOk && !pfdChart ? "; the dashed line on the chart is the long-run availability" : ""}
            {pfdChart ? "; the chart is PFD(t) on a log scale over the SIL bands, the dashed line the PFDavg and the dotted one the SIL limit" : ""}
            {sameWindow && !pfdChart ? "; the grey line is the simulation's estimate over the same window, smoothed" : ""}.
            {exact.cost_note ? ` No exact cost: ${exact.cost_note}` : ""}
          </p>
        )}
        {(exactOk && result.proof_test_note) && <p className="rbd-details-p text-muted sm">{result.proof_test_note}</p>}
        {pfdChart && sameWindow && <SimulatedChart curve={curve} unit={unit} />}

        <DowntimeSplit result={result} unit={unit} />
        <PlanEffect result={result} unit={unit} />
        <AvailabilityCosts result={result} unit={unit} />
        {/* Before the simulation runs, the answer card says why it's needed. */}
        <AvailabilityPolicies result={result} showReason={!needsSim} />

        {hasSim ? (
          <div className="rbd-sim">
            <div className="ds-section-h">
              Simulation{result.current_state ? " from now" : ""}
            </div>
            <RbdNextFailure result={result} unit={unit} />
            {exactOk && <DowntimeBars rows={simPer} title="Simulated share of downtime" />}
            {/* With no exact curve the simulated one is the chart above. */}
            {chartOk && !sameWindow && <SimulatedChart curve={curve} unit={unit} />}
            <p className="rbd-details-p text-muted sm">
              {result.quick ? "Quick estimate: availability" : "Availability"} curve estimated by{" "}
              {formatCount(result.n_simulations)} Monte-Carlo
              replications{result.precision?.antithetic ? " (in antithetic pairs)" : ""}
              {result.quick && result.time_budget_s ? `, a quick run of at most ${formatNumber(result.time_budget_s)} s,` : ""}{" "}
              over {formatNumber(result.t_simulation, { sig: 4 })}{u}
              {curve?.lower?.length && !sameWindow ? `, with a ${intervalWords("confidence band", curve.confidence || 0.95)}` : ""}.
              {precisionNote(result)}
              {result.horizon_shortened && " The window was shortened to keep the simulation quick; the long-run figures don't depend on it."}
            </p>
            {rbdId && (
              <p className="rbd-runs-history"><Link className="link quiet" to={runsPath(rbdId)}>Run history</Link></p>
            )}
          </div>
        ) : !needsSim && onSimulate ? (
          <div className="rbd-sim">
            <div className="ds-section-h">Simulation</div>
            <p className="rbd-details-p text-muted sm">
              A Monte-Carlo simulation adds the spread of outcomes: {noStop?.status === "ok" ? "" : "the chance of no outage, "}percentiles,
              criticality indices (which block trips the system, which restores it) and a confidence band.
              {fromNow && " From now, it also gives the time to the next system failure, its mean residual life and its likely cause."}
            </p>
            <SimulationActions {...simulateProps} />
          </div>
        ) : null}

        {routes.length > 0 && (
          <Fold className="rbd-routes text-muted xs" title="How each figure is computed">
            <ul>
              {routes.map(([k, r]) => (
                <li key={k}>
                  <code>{k}</code> {r.route === "refused" ? "not available" : r.route} — {r.reason}
                </li>
              ))}
            </ul>
          </Fold>
        )}
      </ResultDetails>
    </div>
  );
}

// Details' two-column list of figures, with a hover note where there is one.
function ResultDetailsRows({ rows }) {
  return (
    <dl className="rs-dl">
      {rows.map((r) => (
        <div key={r.label} title={r.title}>
          <dt>{r.label}</dt>
          <dd>{r.value}</dd>
        </div>
      ))}
    </dl>
  );
}

// "Saved result from 3 Oct 2026" for a cached availability result.
export function savedOn(iso) {
  const d = iso ? new Date(iso) : null;
  if (!d || Number.isNaN(d.getTime())) return "Saved result";
  return `Saved result from ${formatDate(d)}`;
}

// The Pro offer: shown when a free user asks for the simulation, and instead
// of an error for a diagram whose figures need it (no exact ones). The full
// simulation is a paid feature; a quick, time-capped one is free a few times
// a day (#147) — offered here when ``offer`` (the 402's) says so.
function AvailabilityUpgrade({ graph, offer = null, capMessage = null, onQuick = null, running = false, what = "availability estimate" }) {
  const exportDiagram = () => {
    // RbdBuilder listens for this event and downloads the saved diagram as a
    // standalone SurPyval + RePyability script (free for every viewer).
    window.dispatchEvent(new CustomEvent("reliafy:rbd-export", { detail: { graph } }));
  };
  const canQuick = !!onQuick && offer && offer.remaining_today > 0 && !capMessage;
  const seconds = quickSeconds(offer);
  return (
    <ProPrompt
      title={canQuick ? <>Run a quick {what} — free.</> : capMessage ? null
        : "The simulation runs thousands of histories — it's part of Pro."}
      actions={(
        <>
          {canQuick && (
            <button type="button" onClick={onQuick} disabled={running}>
              {running ? "Simulating…" : `Run quick simulation (free, ~${seconds} s)`}
            </button>
          )}
          <button type="button" className="secondary" onClick={exportDiagram}>
            Download and run it yourself
          </button>
        </>
      )}
    >
      {canQuick ? (
        <>
          This diagram's figures need the simulation. A quick one runs for about {seconds} s and reports how many
          replications it ran and how precise the estimate is. {offer.remaining_today} of {offer.per_day} free runs
          left today. Pro runs the full simulation for a tighter estimate.
        </>
      ) : capMessage || "Subscribe to Pro to run it here."}
    </ProPrompt>
  );
}

// "As of now": each block's state now. A repairable block can be down (with
// how long it has been in repair, #155); a non-repairable one has failed for
// good (#173). Either can have run some time since new.
function AsOfPanel({ blocks, states, onChange, unitLabel, repairable, sources = {}, agesNote = null }) {
  const outMode = repairable ? "down" : "failed";
  return (
    <div className="rbd-asof-panel">
      <p className="text-muted m-0">
        {repairable
          ? "Mark blocks that are down now (with how long they've been in repair) or set how long " +
            "they've been running since new or their last renewal. Blocks left as New start new."
          : "Mark blocks that have failed, or set how long they've been running. Results then run " +
            "from now: the remaining life. Blocks left as New start new."}
      </p>
      {agesNote && <p className="text-muted m-0">{agesNote}</p>}
      <ScrollCue className="rbd-avail-imp-scroll rbd-asof-scroll">
        <table className="table table-numbers">
          <thead>
            <tr>
              <th>Block</th>
              <th className="lbl">State now</th>
              <th>{repairable ? "Time" : "Running for"}{unitLabel}</th>
            </tr>
          </thead>
          <tbody>
            {blocks.map((b) => {
              const st = states[b.id] || { mode: "new", value: "" };
              // A state set before the diagram changed kind reads as this kind's.
              const mode = st.mode === "down" || st.mode === "failed" ? outMode : st.mode;
              const timed = mode === "age" || mode === "level" || (repairable && mode === "down");
              return (
                <tr key={b.id} className={mode === outMode ? "is-down" : ""}>
                  <td>
                    {b.label}
                    {sources[b.id] && (
                      <small className={"rbd-asof-source" + (sources[b.id].missing || sources[b.id].guessed ? " is-caveat" : " text-muted xs")}>
                        {sources[b.id].text}
                      </small>
                    )}
                  </td>
                  <td className="lbl">
                    <Select
                      value={mode}
                      aria-label={`${b.label} state now`}
                      onChange={(e) => onChange(b.id, { mode: e.target.value })}
                    >
                      <option value="new">New</option>
                      <option value="age">Running</option>
                      {b.wear && !repairable && <option value="level">Measured wear</option>}
                      <option value={outMode}>{repairable ? "Down" : "Failed"}</option>
                    </Select>
                  </td>
                  <td>
                    {!timed ? (
                      <span className="text-muted sm">—</span>
                    ) : (
                      <TextInput
                        size="compact" type="number" inputMode="decimal"
                        min="0"
                        step="any"
                        value={st.value}
                        placeholder={mode === "down" ? "in repair for" : mode === "level" ? "wear now" : "age"}
                        aria-label={mode === "down" ? `${b.label}: time into its repair` : mode === "level" ? `${b.label}: wear measured now` : `${b.label}: age`}
                        onChange={(e) => onChange(b.id, { value: e.target.value })}
                      />
                    )}
                    {mode === "level" && b.wear && (
                      <small className="text-muted xs"> {b.wear.unit} (limit {b.wear.limit}{b.wear.unit ? ` ${b.wear.unit}` : ""})</small>
                    )}
                    {timed && mode !== "level" && b.own && (
                      <small className="text-muted xs"> {String(b.own).toLowerCase()}</small>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </ScrollCue>
    </div>
  );
}

// The reliability view's settings: one component for both kinds of diagram, a non-repairable
// diagram's reliability and a repairable one's Reliability view (the time to its first system
// failure). The horizon (``horizon``: the x-axis limit, or a repairable diagram's presets and
// Custom), the time the answer is read at, the system's age (non-repairable only: ``ageNow``),
// the design life, the confidence band and "As of now"; then the action.
function ReliabilityInputs({ horizon, unitLabel, unitWords = null, evalT, onEvalT, evalLabel, tMax, ageNow = null, targetPct, onTargetPct,
                             targetCheck, band, onBand, asOf, onAsOf, action, className = "" }) {
  return (
    <div className={"calc-controls rbd-calc-inputs" + (className ? ` ${className}` : "")}>
      {horizon}
      <Field label={evalLabel}>
        <QuantityInput label={`${evalLabel}${unitLabel}`} unit={unitWords} chars={8} min="0" max={tMax || undefined}
                       value={evalT} onChange={onEvalT} />
      </Field>
      {ageNow && (
        <Field label="Age now">
          <QuantityInput label={`Age now${unitLabel}`} unit={unitWords} chars={8} min="0" placeholder="0"
                         value={ageNow.value} onChange={ageNow.onChange} />
        </Field>
      )}
      <PercentField label="Design life at R" title="The design life: how long system reliability stays at or above this"
        value={targetPct} onChange={onTargetPct} check={targetCheck} placeholder="90" />
      <BandControls value={band} onChange={onBand} />
      <AsOfToggle checked={asOf} onChange={onAsOf} />
      {!asOf && action}
    </div>
  );
}

// A repairable diagram's two answers (inner views of the Calculator tab): the availability, and the
// reliability, the time to the first system failure.
const VIEWS = [
  { value: "availability", label: "Availability", title: "How much of the time the system is up, with repairs" },
  { value: "reliability", label: "Reliability", title: "How long until the system first goes down, and the chance it runs a time without a stoppage" },
];

// Window presets for a repairable diagram (#311), in hours.
const WINDOW_PRESETS = [
  { id: "month", label: "1 month", hours: 730 },
  { id: "year", label: "1 year", hours: 8760 },
  { id: "5y", label: "5 years", hours: 43800 },
];

export default function RbdCalculator({
  graph, validation, stale: checkStale, onValidate = null, rbdId = null, name = null, onBuild, onProduction = null,
  onNodeData = null, onConditions = null, onCurrentState = null, onTime = null, onOpenBlock = null,
  onFixVote = null,
}) {
  const [result, setResult] = useState(null);
  // The diagram the shown result is for. A result is never shown as current
  // for a diagram that has changed since, even once the change passes the
  // check: a Valid check doesn't mean the new diagram was calculated.
  const graphSig = graphSignature(graph);
  const [resultSig, setResultSig] = useState(null);
  const stale = resultIsStale({ result, resultSig, graphSig, checkStale });
  const [phase, setPhase] = useState("idle"); // idle | calculating | error
  const [error, setError] = useState(null);
  const [needsPro, setNeedsPro] = useState(false); // 402 pro_required (availability)
  const [quickOffer, setQuickOffer] = useState(null); // free quick runs: {seconds, per_day, remaining_today}
  const [capMessage, setCapMessage] = useState(null); // 429: today's free runs used
  const [retryable, setRetryable] = useState(null); // 503: the calculation service couldn't take it
  const [job, setJob] = useState(null); // {job_id, status, queue_position} while queued/running
  // The simulation in flight, so Cancel can stop it (jobCancel.js).
  const runGuard = useRef(null);
  if (!runGuard.current) runGuard.current = createRunGuard();
  const [cancelNote, setCancelNote] = useState(null);
  const [tMax, setTMax] = useState(""); // x-axis 'to' limit (blank = auto)
  const [atT, setAtT] = useState(""); // repairable: the time A(t) is read at ("Availability at")
  const [evalT, setEvalT] = useState(""); // time at which R(t)/F(t) is read off
  // Whether "To" / "Evaluate at" hold the values a calculation filled in
  // (auto) rather than ones the user typed. An auto "To" isn't sent back, so
  // the next calculation sizes its own axis — as of now, to the remaining
  // life rather than the from-new range. A typed value always wins.
  const [tMaxAuto, setTMaxAuto] = useState(true);
  const [evalTAuto, setEvalTAuto] = useState(true);
  // The time the answer is read at, told to the editor so the fault tree opens at it too.
  useEffect(() => {
    const t = Number(evalT);
    onTime?.(evalT !== "" && Number.isFinite(t) && t > 0 ? t : null);
  }, [evalT]); // eslint-disable-line react-hooks/exhaustive-deps
  const [condAge, setCondAge] = useState(""); // conditional survival age s
  const [covValues, setCovValues] = useState({}); // {nodeId: {covName: value}}
  const [calcSig, setCalcSig] = useState(null); // inputs used for the last calc
  const [showCov, setShowCov] = useState(false);
  // Confidence band (#103), with intervals at several B-lives and times (#325).
  // ``on: null`` follows the default (bandDefault): on where every block has a saved, fitted
  // model and the diagram is small enough to work it out quickly; a tick or untick then holds.
  const [band, setBand] = useState({ on: null, level: 0.9, b_lives: [1, 10, 50], times: [] });
  const bandAuto = useMemo(() => bandDefault(graph.nodes), [graph.nodes]);
  const bandOn = band.on ?? bandAuto.on;
  // Whether the band was asked for on the run shown, and why not: the result's statement on bounds.
  const [runBand, setRunBand] = useState(null);
  const [bandRerun, setBandRerun] = useState(0);
  // "As of now" — the blocks' current states: repairable (#155) and
  // non-repairable (#173, where a failed block stays failed).
  const [asOf, setAsOf] = useState(false);
  const [blockStates, setBlockStates] = useState({}); // {nodeId: {mode: "new"|"age"|"down"|"failed", value}}
  // Each block's age from the item fitted at its position (a diagram built from the tree), read
  // when "As of now" is ticked: {sources: {nodeId: {text, missing?, guessed?}}, note}.
  const [treeAges, setTreeAges] = useState({ sources: {}, note: null });
  // Non-repairable (#173): the design life, the time R(t) falls to this (%).
  const [targetPct, setTargetPct] = useState("90");
  const [busy, setBusy] = useState(null); // null | "exact" | "simulate": what the running request adds
  const [checking, setChecking] = useState(false); // validating before a calculation
  const [customWindow, setCustomWindow] = useState(false); // "Custom" chosen: its number input shows
  const [top, setTop] = useState({ pending: true }); // What to improve's top lever, for the answer card
  // A repairable diagram's view: its availability, or its reliability (the time to the first system
  // failure). A non-repairable diagram has the reliability only. Each view keeps its own result.
  const [view, setView] = useState("availability");
  const relView = !graph.repairable || view === "reliability";
  const viewRef = useRef(view);
  viewRef.current = view;
  const stash = useRef({});

  const unitLabel = graph.unit ? ` (${unitInText(graph.unit)})` : "";
  const unitWords = graph.unit ? unitInText(graph.unit) : null;
  // Calculate validates first when the diagram hasn't been checked (#300), so
  // it's only held back by a check that failed.
  const blocked = !!validation && !checkStale && !validation.can_calculate;
  // Blocks counted only on the phases of a mission (landings): the answers over time have nothing to
  // count them by, so Calculate asks for none; the phased mission below is the answer.
  const countedOnly = !!validation && !checkStale ? missionOnly(validation) : "";
  const hpu = hoursPerUnit(graph.unit);

  // Blocks whose non-repairable model is a guessed starting point (the assistant marks
  // them placeholder:true). The numbers run fine; the results just aren't real.
  // Counted through every sub-system by the server (the diagram's check); until it has checked
  // a diagram with sub-systems, the count is asked for here (W2: never "1 placeholder" for 27).
  const [heldTally, setHeldTally] = useState(null); // {sig, held}
  const withSubs = hasSubsystems(graph);
  const graphRef = useRef(graph);
  graphRef.current = graph;
  const checked = !!validation?.placeholder_blocks;
  useEffect(() => {
    if (!withSubs || checked) return undefined;
    let live = true;
    validateRbd(graphRef.current)
      .then((v) => { if (live) setHeldTally({ sig: graphSig, held: v?.placeholder_blocks || null }); })
      .catch(() => {});
    return () => { live = false; };
  }, [withSubs, checked, graphSig]);
  const phNote = useMemo(
    () => placeholderNote(graph, validation?.placeholder_blocks || (heldTally?.sig === graphSig ? heldTally.held : null)),
    [graph, validation, heldTally, graphSig]
  );

  // Nodes backed by a proportional-hazards model need covariate values before
  // they can be evaluated.
  const covNodes = useMemo(
    () =>
      (graph.nodes || [])
        .filter(
          (n) =>
            n.data?.model?.kind === "regression" &&
            (n.data.model.covariates || []).length
        )
        .map((n) => ({
          id: n.id,
          label: n.data.label || n.id,
          covariates: n.data.model.covariates,
          modelId: n.data.model.modelId || n.data.model.model_id || null,
          schedules: n.data.covariate_schedules || null, // #52
        })),
    [graph.nodes]
  );

  const covValue = (node, c) => covValues[node.id]?.[c.name] ?? c.default;

  // Blocks whose covariates were left open at their positions (NSWC-11, ALT, PH): what each still
  // needs, from the server, so the calculator says which blocks need what before it runs.
  const bound = useMemo(() => boundNodes(graph), [graph]);
  const [showBound, setShowBound] = useState(false);
  const [boundNeeds, setBoundNeeds] = useState([]);
  const boundSig = JSON.stringify([bound.map((n) => [n.id, n.data]), graph.conditions || []]);
  useEffect(() => {
    if (!bound.length) { setBoundNeeds([]); return undefined; }
    let live = true;
    const t = setTimeout(() => {
      getBoundBlocks({ nodes: bound, conditions: graph.conditions || [] })
        .then((d) => live && setBoundNeeds((d.blocks || []).map((b) => b.needs || b.problem).filter(Boolean)), () => {});
    }, 250);
    return () => { live = false; clearTimeout(t); };
  }, [boundSig]); // eslint-disable-line react-hooks/exhaustive-deps

  // The covariate payload sent to the backend (filled with defaults).
  const covPayload = () => {
    const out = {};
    for (const node of covNodes) {
      out[node.id] = {};
      for (const c of node.covariates) out[node.id][c.name] = covValue(node, c);
    }
    return out;
  };

  // The blocks a current state can be given: components not pinned working/failed.
  const stateBlocks = useMemo(
    () =>
      (graph.nodes || [])
        // A condition-based block is already as of now (its unit's age from
        // its readings): another age would condition it twice.
        // A one-shot block (a chance per demand) has no age either.
        .filter((n) => n.type === "component" && !["working", "failed"].includes(n.data?.state)
          && n.data?.model?.kind !== "joint" && n.data?.model?.kind !== "per_demand")
        // A block counted in landings or starts (no usage rate) takes its age in them: a mission whose
        // phases count them runs it on them.
        .map((n) => ({ id: n.id, label: n.data?.label || n.id,
                       own: needsUsageRate(n.data?.model, graph.unit) ? n.data.model.unit : null,
                       // A wear block can be given its wear measured today instead of an age.
                       wear: n.data?.model?.kind === "wear" ? { unit: n.data.model.level_unit || "", limit: n.data.model.threshold } : null })),
    [graph.nodes, graph.unit]
  );

  // "As of now" on a diagram saved from (or linked to) the tree: read each block's age from the
  // item fitted at its position, fill the blocks not set yet, and say where each came from (or why
  // a block has none). Without the tree (a hand-drawn diagram, Maintenance off) nothing changes.
  const stateBlocksRef = useRef(stateBlocks);
  stateBlocksRef.current = stateBlocks;
  useEffect(() => {
    if (!asOf || !rbdId) return undefined;
    let live = true;
    getRbdAgesNow(rbdId, graphRef.current)
      .then((ages) => {
        if (!live || !ages) return;
        // The words beside each block don't depend on what the user set; the states do, so they're
        // filled from the latest states inside the updater (a block the user set keeps its value).
        const { sources } = prefillAges(ages, stateBlocksRef.current, {});
        setBlockStates((prev) => prefillAges(ages, stateBlocksRef.current, prev).states);
        const filled = Object.values(ages.blocks || {}).filter((r) => r.age != null).length;
        setTreeAges({
          sources,
          note: ages.position
            ? `Ages read from what's fitted on the tree under ${ages.position.name}${filled ? "" : " (none found)"}: change any you know better.`
            : null,
        });
      })
      .catch(() => { if (live) setTreeAges({ sources: {}, note: null }); });
    return () => { live = false; };
  }, [asOf, rbdId, graphSig]); // eslint-disable-line react-hooks/exhaustive-deps

  const jointBlocks = useMemo(
    () => (graph.nodes || []).filter((n) => n.data?.model?.kind === "joint").map((n) => n.data?.label || n.id),
    [graph.nodes]
  );

  // The current state sent to the backend: {id: {down: true, since} | {age}}
  // for a repairable diagram, {id: {failed: true} | {age}} for a non-repairable one.
  const statePayload = () => {
    if (!asOf) return null;
    const out = {};
    for (const b of stateBlocks) {
      const st = blockStates[b.id];
      if (!st || st.mode === "new") continue;
      const v = st.value === "" || st.value == null ? 0 : Number(st.value);
      const isOut = st.mode === "down" || st.mode === "failed"; // down (repairable) or failed
      if (isOut && graph.repairable) out[b.id] = { down: true, since: v };
      else if (isOut) out[b.id] = { failed: true };
      else if (st.mode === "age" && v > 0) out[b.id] = { age: v };
      else if (st.mode === "level" && b.wear && st.value !== "" && st.value != null) out[b.id] = { level: v };
    }
    return Object.keys(out).length ? out : null;
  };

  // The design life's target reliability (0–1), or null when blank or invalid.
  // Typed as 90 (percent.js): 0.9 is asked about, not taken as 0.9%.
  const targetCheck = readPercents("rbdDesignLife", { reliability: targetPct }).checks.reliability;
  const target = !relView ? null : targetCheck.state === "ok" ? targetCheck.fraction : null;

  // Signature of the calculation inputs, so we can tell when the shown result
  // is out of date with the current "To" / covariate / conditional selections.
  const bandSig = bandOn ? JSON.stringify([band.level, band.b_lives, band.times]) : null;
  const tSent = tMax === "" || tMaxAuto ? null : Number(tMax); // null: the backend sizes the axis
  // The importance measures are ranked at the time the user typed in
  // "Evaluate at t" (non-repairable); none typed, the backend's default (the
  // 90%-reliability time). An automatic value filled in by a calculation isn't sent.
  const atSent = relView && !evalTAuto && evalT !== "" && Number(evalT) > 0 ? Number(evalT) : null;
  // Download as Python (in the builder's ⋯ menu) uses the same time.
  useEffect(() => {
    window.dispatchEvent(new CustomEvent(RBD_EVALUATE_AT_EVENT, { detail: atSent }));
  }, [atSent]);
  // Repairable: the time the point availability is read at (blank or not above 0: none asked).
  const atTimeSent = !relView && atT !== "" && Number(atT) > 0 ? Number(atT) : null;
  // The Reliability view of a repairable diagram: the time to the first system failure.
  const firstFailure = !!graph.repairable && relView;
  const inputSig = JSON.stringify({
    t: tSent, ts: atTimeSent, s: asOf || graph.repairable ? "" : condAge, cov: covPayload(), band: relView ? bandSig : null,
    now: statePayload(), target, at: atSent, ff: firstFailure,
  });
  const dirty = result != null && calcSig != null && inputSig !== calcSig;

  // The option the "Window" control shows — a preset, the long run, or
  // Custom (any other window, typed) — and the automatic window in years
  // (#300: "auto" chose 35,521 h when a year was wanted).
  const matchedPreset = tMax === "" || tMaxAuto
    ? "long"
    : (hpu && WINDOW_PRESETS.find((w) => Math.abs(Number(tMax) * hpu - w.hours) < 1e-6 * w.hours)?.id) || null;
  const windowPreset = customWindow || !matchedPreset ? "custom" : matchedPreset;
  const autoWindow = (() => {
    const w = result?.kind === "repairable" ? result.exact?.window ?? result.t_simulation : null;
    if (!w || !hpu || !(tMax === "" || tMaxAuto)) return null;
    const years = (w * hpu) / 8760;
    return `≈ ${formatNumber(years, { sig: 2 })} year${years === 1 ? "" : "s"}`;
  })();
  // The window the shown result was calculated over (null: the long run), and in words.
  const sentT = (() => {
    try {
      return calcSig ? JSON.parse(calcSig).t ?? null : null;
    } catch {
      return null;
    }
  })();
  const sentWindowLabel = (() => {
    const t = sentT;
    if (t == null) return null;
    const p = hpu && WINDOW_PRESETS.find((w) => Math.abs(t * hpu - w.hours) < 1e-6 * w.hours);
    return p ? p.label : `${formatNumber(t)}${graph.unit ? ` ${unitInText(graph.unit)}` : ""}`;
  })();

  // ``simulate`` asks for the (paid) simulation; ``exact`` for the exact
  // figures of a diagram above the automatic size cap. A plain Calculate of a
  // repairable diagram gets the exact figures (free) and any saved simulation.
  // ``quick`` asks for a free, time-capped simulation (users without Pro, #147).
  const runCalculation = async (force = false, { simulate = false, exact = false, quick = false, evaluateAt = undefined } = {}) => {
    // The importance time: the one typed, or (from "Rank at") the one shown.
    const atUsed = evaluateAt !== undefined ? evaluateAt : atSent;
    setPhase("calculating");
    setBusy(simulate || force || quick ? "simulate" : exact ? "exact" : null);
    setError(null);
    setRetryable(null);
    setNeedsPro(false);
    setCapMessage(null);
    setJob(null);
    setCancelNote(null);
    const sentSig = graphSig;
    // A simulation can take a while: a token lets Cancel stop it even while
    // it computes in the request itself.
    const token = graph.repairable && (simulate || force || quick) ? runGuard.current.start() : null;
    const ranView = view;
    const superseded = () => token != null && !runGuard.current.isCurrent(token);
    try {
      const cov = covPayload();
      // As of now replaces the whole-system "given survived to" age.
      const sInput = asOf || graph.repairable ? "" : condAge;
      const s = sInput === "" ? null : Number(sInput);
      const now = statePayload();
      const res = await analyzeRbd(
        graph,
        tSent,
        cov,
        s,
        // Saved repairable diagrams can be served a saved availability result.
        {
          rbdId: graph.repairable ? rbdId : null,
          force,
          band: bandOn && relView
            ? { level: band.level, b_lives: band.b_lives, times: band.times?.length ? band.times : null }
            : null,
          ...(firstFailure ? { firstFailure: true, quick } : {}),
          ...(!relView
            ? {
                simulate: simulate || force || quick,
                quick,
                currentState: now,
                // Keep large diagrams' exact figures once asked for.
                exact: exact || result?.exact?.status === "ok",
                runToken: token,
                times: atTimeSent != null ? [atTimeSent] : null,
              }
            : { currentState: now, targetReliability: target, evaluateAt: atUsed }),
        }
      );
      if (superseded()) return; // cancelled while it ran
      runGuard.current.finish(token);
      if (viewRef.current !== ranView) return; // the other view was opened while it ran
      // "As of now" asked with every block left New: the figures are the new-equipment ones, and the
      // result says so rather than reading as an answer from today's ages.
      setResult(asOf && relView && !res?.current_state ? { ...res, as_of_all_new: true } : res);
      setRunBand({ asked: bandOn && relView, reason: bandOn ? null : band.on === false ? "off" : bandAuto.reason });
      setResultSig(sentSig);
      // The blocks' states the figures are from, for the phased mission beside them.
      if (onCurrentState) onCurrentState(res.current_state || null);
      if (res.free_sims) setQuickOffer(res.free_sims);
      if (res.job) {
        // The exact figures now; the simulation is queued on the calculation
        // service (#146): poll until it's done.
        setJob(res.job);
      }
      // Repairable diagrams return an availability payload (no reliability grid).
      if (res.kind !== "repairable") {
        // Prefill the prompts with the range actually used so the user can see
        // and adjust them (refreshed while they're still the auto values).
        const limit = res.time[res.time.length - 1];
        if (tSent == null) {
          setTMax(roundSig(limit, 4));
          setTMaxAuto(true);
        }
        // A "Rank at" run made the box's time a typed one: it stays.
        if (evaluateAt === undefined && (evalT === "" || evalTAuto)) {
          setEvalT(roundSig(limit / 2, 4));
          setEvalTAuto(true);
        }
      }
      setCalcSig(JSON.stringify({ t: tSent, ts: atTimeSent, s: sInput, cov, band: relView ? bandSig : null, now, target, at: atUsed, ff: firstFailure }));
      if (!res.job) {
        setPhase("idle");
        setBusy(null);
      }
    } catch (err) {
      if (superseded()) return;
      runGuard.current.finish(token);
      if (viewRef.current !== ranView) return;
      setBusy(null);
      if (err.status === 402 && err.code === "pro_required") {
        // A simulation-only diagram (no exact figures): the paywall — with
        // the free quick run where it's offered.
        setResult(null);
        setQuickOffer(err.data?.quick || null);
        // A standby block set to be simulated (#363): the library's plain refusal and what Pro adds.
        if (err.data?.simulated_block) setCapMessage(err.message);
        setNeedsPro(true);
        setPhase("idle");
        return;
      }
      if (err.status === 429 && err.code === "free_sim_cap") {
        // Today's free quick runs are used: say so where the offer was.
        setQuickOffer(err.data?.quick || null);
        setCapMessage(err.message);
        if (!result) setNeedsPro(true);
        setPhase("idle");
        return;
      }
      if (err.status === 503) setRetryable({ force, simulate, exact, quick });
      // A result for another version of the diagram isn't this one's answer:
      // the error stands alone, not above a result it contradicts.
      if (resultSig !== sentSig) setResult(null);
      setError(err.message);
      setPhase("error");
    }
  };

  // Validate first when the diagram hasn't been checked since it changed
  // (#300: the check is lost on save, and the Builder tab was the only way).
  // New band targets (#325) recalculate at once, with the band as now set.
  useEffect(() => {
    if (bandRerun > 0) calculate(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bandRerun]);

  const calculate = async (force = false, opts = {}) => {
    let v = validation;
    if ((!v || checkStale) && onValidate) {
      setChecking(true);
      try {
        v = await onValidate();
      } finally {
        setChecking(false);
      }
    }
    if (!v?.can_calculate) return;
    if (missionOnly(v)) {
      setError(null);
      return;
    }
    setTop({ pending: true });
    runCalculation(force, opts);
  };

  // Cancel the simulation: stop waiting now, and tell the server (the job,
  // or the run computing in the request) so its result is thrown away.
  const cancelSimulation = () => {
    const id = job?.job_id || runGuard.current.cancel();
    runGuard.current.cancel();
    setJob(null);
    setBusy(null);
    setPhase("idle");
    setCancelNote(CANCELLED_TEXT);
    if (id) cancelRbdJob(id).catch(() => {}); // the page has stopped either way
  };

  // Poll the in-flight job until it finishes. Survives transient network
  // errors (keeps trying, more slowly); gives up after a run of failures.
  const jobId = job?.job_id;
  useEffect(() => {
    if (!jobId) return undefined;
    let cancelled = false;
    let timer = null;
    let delay = POLL_FIRST_MS;
    let failures = 0;
    setPhase("calculating");
    setBusy("simulate");
    const finish = () => {
      setJob(null);
      setBusy(null);
    };
    const poll = async () => {
      try {
        const view = await getRbdJob(jobId);
        if (cancelled) return;
        failures = 0;
        if (view.status === "done") {
          finish();
          // The whole payload: the simulation with the exact figures beside it (kept for the
          // Availability view when the Reliability view is open).
          if (viewRef.current === "availability") setResult(view.result);
          else stash.current.availability = { ...(stash.current.availability || {}), result: view.result };
          setPhase("idle");
          return;
        }
        if (view.status === "failed") {
          finish();
          setError(view.error || "The calculation failed.");
          setPhase("error");
          return;
        }
        if (view.status === "cancelled") {
          // Cancelled elsewhere (another tab, the run history).
          finish();
          setCancelNote(CANCELLED_TEXT);
          setPhase("idle");
          return;
        }
        setJob((prev) => (prev && prev.job_id === jobId ? { ...prev, ...view } : prev));
      } catch (err) {
        if (cancelled) return;
        if (err.status === 404 || ++failures >= 6) {
          finish();
          setError(err.status === 404 ? "The calculation was lost — run it again." : err.message);
          setPhase("error");
          return;
        }
      }
      delay = Math.min(delay * 1.3, POLL_MAX_MS);
      timer = setTimeout(poll, delay);
    };
    timer = setTimeout(poll, POLL_FIRST_MS);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [jobId]);

  // After a reload, pick up this diagram's simulation if one is still in flight.
  const resumed = useRef(null);
  useEffect(() => {
    if (!rbdId || !graph.repairable || resumed.current === rbdId) return;
    resumed.current = rbdId;
    getActiveRbdJob(rbdId)
      .then(({ job: active }) => {
        if (active && (active.status === "queued" || active.status === "running")) setJob(active);
      })
      .catch(() => {}); // nothing to resume
  }, [rbdId, graph.repairable]);

  // ?calc=1 (or ?compare=, which needs an answer to compare with): Calculate pressed once, as the
  // page opens, when the saved diagram is in (urlAsks.js).
  const autoCalc = useRef(urlAsk("calc") === "1" || !!urlAsk("compare"));
  useEffect(() => {
    if (!autoCalc.current || !graph?.nodes?.length || diagramGap(graph)) return;
    autoCalc.current = false;
    calculate(false);
  }); // eslint-disable-line react-hooks/exhaustive-deps

  // Open the other view of a repairable diagram: each keeps its own result, so going back shows it again.
  const switchView = (v) => {
    if (v === view) return;
    stash.current[view] = { result, resultSig, calcSig, runBand };
    const back = stash.current[v] || {};
    setResult(back.result ?? null);
    setResultSig(back.resultSig ?? null);
    setCalcSig(back.calcSig ?? null);
    setRunBand(back.runBand ?? null);
    setError(null);
    setRetryable(null);
    setNeedsPro(false);
    setCapMessage(null);
    if (phase === "calculating" && !job) setPhase("idle");
    setView(v);
  };

  const setBlockState = (id, patch) =>
    setBlockStates((prev) => ({ ...prev, [id]: { mode: "new", value: "", ...prev[id], ...patch, fromTree: false } }));

  // Nothing to calculate yet (#271): a next step in place of the controls
  // (and of any result from before the blocks went).
  const gap = diagramGap(graph);
  if (gap) {
    return (
      <div className="rbd-calc">
        <RbdEmptyState
          gap={gap}
          goal={graph.repairable ? "calculate the system's availability" : "calculate the system's reliability"}
          onBuild={onBuild}
        />
      </div>
    );
  }

  // The action comes after the settings it uses: settings, then Calculate,
  // then the answer.
  const action = (
    <div className="rbd-calc-actions">
      <button
        data-wt="rbd-calculate"
        // The next step until there's a current result; then the results'
        // own action (a simulation, say) is the primary one.
        className={result && !stale && !dirty ? "secondary" : ""}
        onClick={() => calculate(false)}
        disabled={blocked || !!countedOnly || checking || phase === "calculating"}
        title={blocked || countedOnly ? undefined : "Check the diagram and calculate"}
      >
        {checking
          ? "Checking…"
          : phase === "calculating"
          ? "Calculating…"
          : result && !stale
          ? "Recalculate"
          : "Calculate"}
      </button>
      <Reason>
        {blocked ? "Fix the diagram's problems first (below)"
          : countedOnly ? `Some blocks count ${countedOnly}, which only the phased mission below counts: its answer is this diagram's.`
          : null}
      </Reason>
      {phase === "calculating" && busy === "simulate" && !job && (
        <button type="button" className="secondary" onClick={cancelSimulation}>
          Cancel
        </button>
      )}
      {dirty && (
        <span className="text-muted">Recalculate to apply your changes.</span>
      )}
      {job && (
        <span className="rbd-job-status text-muted sm" role="status" aria-live="polite">
          {jobStatusText(job)}
        </span>
      )}
    </div>
  );

  // The horizon of a non-repairable diagram: the x-axis limit.
  const toInput = (
    <Field label="To — x-axis limit">
      <QuantityInput
        label={`To${unitLabel} — x-axis limit`} unit={unitWords} chars={8}
        min="0"
        placeholder="auto"
        value={tMax}
        onChange={(v) => {
          setTMax(v);
          setTMaxAuto(v === "");
        }}
      />
    </Field>
  );
  // A horizon typed or picked in the Reliability view is also the time the answer is read at
  // ("the chance it runs 1 year without a stoppage"); Evaluate at t can still be changed.
  const answerAtHorizon = (value) => {
    if (!relView) return;
    setEvalT(value);
    setEvalTAuto(value === "");
  };
  // The horizon of a repairable diagram (#311): the presets, the long run (Auto in the Reliability
  // view: no long run there) or Custom with one number.
  const windowControl = (
    <>
      <SegmentedControl
        label={asOf ? "Out to (from now)" : "Out to (the horizon)"}
        showLabel
        value={windowPreset}
        onChange={(v) => {
          if (v === "custom") {
            setCustomWindow(true);
            return;
          }
          setCustomWindow(false);
          const p = WINDOW_PRESETS.find((w) => w.id === v);
          const value = p ? String(roundSig(p.hours / hpu, 6)) : "";
          setTMax(value);
          setTMaxAuto(!p);
          if (p) answerAtHorizon(value);
        }}
        options={[
          ...(hpu ? WINDOW_PRESETS.map((w) => ({ value: w.id, label: w.label })) : []),
          relView
            ? { value: "long", label: "Auto", title: "An automatic horizon, sized to the system" }
            : { value: "long", label: "Long run", title: "The long-run (steady-state) availability; figures over time use an automatic horizon" },
          { value: "custom", label: "Custom", title: "A horizon of your own length" },
        ]}
      />
      {windowPreset === "custom" && (
        <QuantityInput
          chars={10}
          min="0"
          label={`Horizon${unitLabel}`} unit={unitWords}
          placeholder={autoWindow ? `auto (${autoWindow})` : "length"}
          value={tMax === "" || tMaxAuto ? "" : tMax}
          onChange={(v) => {
            setTMax(v);
            setTMaxAuto(v === "");
            answerAtHorizon(v);
          }}
        />
      )}
    </>
  );

  return (
    <div className="rbd-calc">
      {phNote && !(validation?.needs_model?.length && !checkStale) && (
        <div className={`rbd-placeholder-note${phNote.mostly ? " is-most" : ""}`} role="status">
          {phNote.text}
        </div>
      )}

      {bound.length > 0 && (
        <div className="rbd-cov-bar rbd-bound-bar">
          <button className="secondary" onClick={() => setShowBound(true)} disabled={!onNodeData}>
            Covariates…
          </button>
          <span className="text-muted" role="status">
            {bound.length} block{bound.length === 1 ? " takes" : "s take"} covariates set here (left open at {bound.length === 1 ? "its position" : "their positions"})
            {boundNeeds.length ? `. Still needed: ${boundNeeds.join("; ")}.` : ": every one has a value."}
          </span>
        </div>
      )}

      {covNodes.length > 0 && (
        <div className="rbd-cov-bar">
          <button className="secondary" onClick={() => setShowCov(true)}>
            Set covariates
          </button>
          <span className="text-muted">
            {covNodes.length} proportional-hazards node
            {covNodes.length === 1 ? "" : "s"} —{" "}
            {covNodes
              .map(
                (node) =>
                  `${node.label}: ` +
                  node.covariates
                    .map((c) => covariateWords(c.name, covValue(node, c), node.schedules?.[c.name]))
                    .join(", ")
              )
              .join(" · ")}
          </span>
        </div>
      )}

      {graph.repairable && (
        <SegmentedControl size="sm" label="Answer" value={view} onChange={switchView} options={VIEWS} className="rbd-view-switch" />
      )}

      {relView && (
        <ReliabilityInputs
          horizon={graph.repairable ? windowControl : toInput}
          className={graph.repairable ? "rbd-window" : ""}
          unitLabel={unitLabel}
          unitWords={unitWords}
          evalT={evalT}
          onEvalT={(v) => {
            setEvalT(v);
            setEvalTAuto(v === "");
          }}
          evalLabel={!asOf && Number(condAge) > 0 ? "Further time" : "Evaluate at t"}
          tMax={tMax}
          ageNow={!asOf && !graph.repairable ? { value: condAge, onChange: setCondAge } : null}
          targetPct={targetPct}
          onTargetPct={setTargetPct}
          targetCheck={targetCheck}
          band={{ ...band, on: bandOn }}
          onBand={setBand}
          asOf={asOf}
          onAsOf={setAsOf}
          action={action}
        />
      )}

      {relView && asOf && (
        <div className="rbd-asof stack">
          <AsOfPanel
            blocks={stateBlocks}
            states={blockStates}
            onChange={setBlockState}
            unitLabel={unitLabel}
            repairable={!!graph.repairable}
            sources={treeAges.sources}
            agesNote={treeAges.note}
          />
          {jointBlocks.length > 0 && (
            <p className="text-muted" style={{ margin: "4px 0 0" }}>
              Already as of now: {jointBlocks.join(", ")} (condition and life, at {jointBlocks.length === 1 ? "its" : "each"}{" "}
              unit's age from its readings).
            </p>
          )}
          {action}
        </div>
      )}

      {!relView && (
        <div className="rbd-asof stack">
          {/* Two questions, each with its own input (as the model pages' calculators ask them):
              "Out to" a horizon (the presets, the long run, or Custom with one number) and
              "Availability at" a time. "As of now" beside them; then the action. */}
          <div className="calc-controls rbd-calc-inputs rbd-window">
            {windowControl}
            <Field label="Availability at t">
              <QuantityInput
                unit={unitWords} chars={8}
                min="0"
                placeholder="a time"
                label={`Availability at t${unitLabel}`}
                value={atT}
                onChange={setAtT}
              />
            </Field>
            <AsOfToggle checked={asOf} onChange={setAsOf} />
            {!asOf && action}
          </div>
          {asOf && (
            <AsOfPanel
              blocks={stateBlocks}
              states={blockStates}
              onChange={setBlockState}
              unitLabel={unitLabel}
              repairable
              sources={treeAges.sources}
              agesNote={treeAges.note}
            />
          )}
          {asOf && action}
        </div>
      )}

      {/* The check shows here only when it has something to say (#313):
          problems, or warnings. */}
      {validation && !checkStale && (!validation.can_calculate || validation.warnings?.length > 0) && (
        <ValidationPanel validation={validation} stale={false} onOpenBlock={onOpenBlock} onFixVote={onFixVote} />
      )}

      {result && stale && phase !== "calculating" && !checking && (
        <p className="text-muted">The diagram has changed since these results: recalculate to update them.</p>
      )}

      {cancelNote && phase !== "calculating" && (
        <p className="text-muted" role="status">{cancelNote}</p>
      )}

      {error && (
        <Callout tone="danger">
          {error}
          {retryable && (
            <div className="rbd-upgrade-actions">
              <button
                type="button"
                className="secondary"
                disabled={phase === "calculating"}
                onClick={() => runCalculation(retryable.force, retryable)}
              >
                Try again
              </button>
            </div>
          )}
        </Callout>
      )}

      {needsPro && !stale && (
        <AvailabilityUpgrade
          graph={graph}
          offer={quickOffer}
          capMessage={capMessage}
          running={phase === "calculating"}
          onQuick={() => runCalculation(false, { quick: true })}
          what={firstFailure ? "estimate of the time to the first failure" : "availability estimate"}
        />
      )}

      {result && !stale && result.kind === "repairable" && result.has_simulation !== false && result.cached && (
        <div className="rbd-saved-note text-muted sm" role="status">
          <span>{savedOn(result.computed_at)} (simulation)</span>
          {result.can_recompute && (
            <button
              type="button"
              className="secondary"
              disabled={phase === "calculating"}
              onClick={() => runCalculation(true)}
              title="Run the availability simulation again"
            >
              Re-run
            </button>
          )}
          {rbdId && <Link to={runsPath(rbdId)}>Run history</Link>}
        </div>
      )}

      {result && !stale && result.kind === "repairable" && (
        <AvailabilityView
          result={result}
          unit={graph.unit}
          graph={graph}
          busy={phase === "calculating" ? busy : null}
          onSimulate={() => runCalculation(false, { simulate: true })}
          onCompute={() => runCalculation(false, { exact: true })}
          onQuick={() => runCalculation(false, { quick: true })}
          capMessage={capMessage}
          job={job}
          onCancel={cancelSimulation}
          voteNodes={validation?.vote_nodes}
          onFixVote={onFixVote}
          windowLabel={sentWindowLabel}
          top={top}
          improve={<WhatToImprove graph={graph} rbdId={rbdId} result={result} onTop={setTop} />}
          tMax={tSent}
          currentState={statePayload()}
          rbdId={rbdId}
          more={<AvailabilityCompare graph={graph} rbdId={rbdId} result={result} tMax={sentT} windowLabel={sentWindowLabel} />}
          production={
            <RbdProduction graph={graph} t={result.exact?.window ?? result.t_simulation ?? null} onProduction={onProduction} />
          }
        />
      )}
      {result && !stale && result.kind === "repairable" && result.quick && !result.can_recompute && (
        <div className="rbd-saved-note text-muted sm rbd-quick-note" role="status">
          <span>
            A quick estimate
            {quickOffer ? ` · ${quickOffer.remaining_today} of ${quickOffer.per_day} free runs left today` : ""}.
          </span>
          <ProLink>Pro runs the full simulation for a tighter estimate</ProLink>
        </div>
      )}

      {result && !stale && result.kind !== "repairable" && (
        <Results
          result={result}
          t={evalT === "" ? null : Number(evalT)}
          tMax={tSent}
          conditionalAge={result.conditional_age || 0}
          name={name}
          bandAsked={result.band ? true : runBand ? runBand.asked : false}
          bandReason={runBand?.reason ?? null}
          graphNodes={graph.nodes}
          voteNodes={validation?.vote_nodes}
          onFixVote={onFixVote}
          onBandTargets={bandOn ? (targets) => { setBand((b) => ({ ...b, ...targets })); setBandRerun((n) => n + 1); } : null}
          // Rank at the time in the box: it becomes a typed time, then the run uses it.
          onRankAt={(at) => { setEvalTAuto(false); calculate(false, { evaluateAt: at }); }}
          ranking={phase === "calculating"}
        />
      )}
      {result && !stale && result.kind !== "repairable" && !graph.repairable && (
        <RbdProduction graph={graph} t={evalT === "" ? null : Number(evalT)} onProduction={onProduction} />
      )}
      {result && !stale && result.kind !== "repairable" && result.kind !== "network" && !graph.repairable && (
        <RbdCompareDesigns graph={graph} rbdId={rbdId} t={evalT === "" ? null : Number(evalT)} />
      )}

      {showBound && (
        <BoundCovariatesModal graph={graph} onClose={() => setShowBound(false)}
                              onApply={({ conditions, nodeData }) => {
                                onConditions?.(conditions);
                                if (onNodeData && Object.keys(nodeData).length) onNodeData(nodeData);
                                setShowBound(false);
                              }} />
      )}
      {showCov && (
        <CovariatesModal
          covNodes={covNodes}
          values={covValues}
          unit={graph.unit}
          tMax={tMax === "" || tMaxAuto ? null : Number(tMax)}
          repairable={!!graph.repairable}
          onApply={(v, schedules) => {
            setCovValues(v);
            // #52: schedules live on their blocks, saved with the diagram.
            // In a repairable diagram (#372) the simulation reads a scheduled block's other covariates
            // from the block itself, so their values are saved with it too.
            const keepValues = (n) => !!graph.repairable && !!schedules?.[n.id];
            const changed = Object.fromEntries(
              covNodes
                .filter((n) => JSON.stringify(n.schedules || null) !== JSON.stringify(schedules?.[n.id] || null) || keepValues(n))
                .map((n) => [n.id, {
                  covariate_schedules: schedules?.[n.id] || null,
                  ...(keepValues(n) ? { covariate_values: v?.[n.id] || null } : {}),
                }])
            );
            if (onNodeData && Object.keys(changed).length) onNodeData(changed);
            setShowCov(false);
          }}
          onClose={() => setShowCov(false)}
        />
      )}
    </div>
  );
}
