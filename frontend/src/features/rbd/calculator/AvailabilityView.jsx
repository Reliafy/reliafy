// Availability results for a repairable RBD: the headline uptime, up/down-time
// figures, and each component's share of downtime (what drags uptime down).
// Also used by the public read-only view.
import { useMemo, useState } from "react";
import Fold from "../../../components/ui/Fold.jsx";
import { Link } from "react-router-dom";
import AvailabilityCosts, { ContractResult, DowntimeRisk, DowntimeSplit, PlanEffect, fmtMoney, per } from "../../../components/AvailabilityCosts.jsx";
import AvailabilityPolicies, { SafetyNotes } from "../../../components/AvailabilityPolicies.jsx";
import RbdSafetyShares from "../../../components/RbdSafetyShares.jsx";
import { precisionNote } from "../../../components/availabilityPrecision.js";
import RbdNextFailure, { meanResidualLife } from "../../../components/RbdNextFailure.jsx";
import { runsPath } from "../../../rbdRuns.js";
import { unitInText } from "../../../components/unitText.js";
import { ResultDetails } from "../../../components/ui/ResultSummary.jsx";
import { expectedTitle, formatChanceSig, formatCount, formatExpected, formatNumber } from "../../../format.js";
import { peakPfdText } from "../../../rbdAtTime.js";
import { hoursPerUnit } from "../../../components/rbdModelText.js";
import { failureFrequencyText } from "../../../rbdCalcText.js";
import { VoteFix } from "../../../components/RbdValidation.jsx";
import ScrollCue from "../../../components/ui/ScrollCue.jsx";
import { blockLabel, importanceRows } from "../../../rbdImportance.js";
import { intervalWords } from "../../../levels.js";
import ColumnTip from "../../../components/ui/ColumnTip.jsx";
import Card from "../../../components/ui/Card.jsx";
import Button from "../../../components/ui/Button.jsx";
import MethodTag from "../../../components/MethodTag.jsx";
import { averagedOver, chanceText, chanceTitle, pctOf, headline, downText, weakestLink, methodLine, noDowntimeText, simulatedWindow, windowDownUp, windowWords, startChanceText, downPerYear, plainWhy, crewWork, crewsTaken, routeLine, runningCost, downInWindow, setBlocksText } from "./availabilityText.js";
import { DowntimeBars, AvailabilityChart, SimulatedChart } from "./AvailabilityCharts.jsx";
import { AnswerCard, SifAnswer, AtTimeAnswer } from "./AvailabilityAnswers.jsx";
import { SimulationActions, QuickTag } from "./SimulationActions.jsx";
import { beforeRow } from "./BeforeAnswer.jsx";
import { alikeGroups } from "../../../rbdAlike.js";
import { hasCapacity, outputAnswer } from "../../../rbdCapacity.js";
import { voteUp } from "../../../rbdVotes.js";
import { contractAnswers, contractRoutes } from "../../../rbdDowntimeRisk.js";
import { meanMovesText } from "../../../rbdImportance.js";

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
  { key: "crit", label: "Share of downtime", fmt: (v) => formatChanceSig(v),
    help: "Long-run share of system downtime caused by this block (failure-oriented criticality: Birnbaum × block unavailability ÷ system unavailability). Exact, at the long-run availabilities. Blocks that fail together (a redundant pair) each count the same downtime, so the column can add to more than 100%; a block of identical units is one row, with the whole block's share." },
  { key: "risk_achievement_worth", label: "RAW", fmt: formatNumber,
    help: "Risk achievement worth: how many times worse system unavailability gets while this block is down." },
  { key: "structural", label: "Structural", fmt: formatNumber,
    help: "From the diagram's structure alone: the share of the other blocks' up/down states in which this block decides whether the system is up. Needs no failure or repair data." },
  { key: "failure_criticality", label: "Drives trips", fmt: (v) => formatChanceSig(v),
    help: "Share of simulated system failures this block's failure triggered." },
  { key: "restoration_criticality", label: "Drives restoration", fmt: (v) => formatChanceSig(v),
    help: "Share of simulated system restorations this block's repair completed." },
];

// What the simulated shares are (#1137): of the system's downtime, overlapping.
const SIM_SHARE_NOTE =
  "The share of the system's simulated downtime during which each block was down. Blocks down " +
  "together (a redundant pair) each count that time, so the shares can add to more than 100%.";

// The columns only the simulation fills.
const SIM_COLS = new Set(["failure_criticality", "restoration_criticality"]);

// Availability results for a repairable diagram, answer first (#311): the
// answer card (availability, weakest link, best improvement — or, for a safety
// function, PFDavg and its SIL), one chart, What to improve, then everything
// else folded under Details, with the method said once there.
// ``windowLabel``: the window the user chose ("1 year"), null for the long
// run; ``top``: What to improve's top lever ({lever, of}, {pending} while it
// works, null for none);
// ``before``: the answer the diagram had before its last change (rbdBefore.js), beside its own.
// ``improve`` and ``more`` are rendered after the chart and inside Details.
// Also used by the public read-only view, which gives the diagram as ``drawn`` (to tell blocks alike), not as the
// ``graph`` being worked on.

export function AvailabilityView({ result, unit, graph = null, onSimulate = null, onCompute = null, busy = null,
                                  onQuick = null, capMessage = null, job = null, windowLabel = null, top = null,
                                  improve = null, more = null, production = null, tMax = null, currentState = null,
                                  rbdId = null, onCancel = null, voteNodes = null, onFixVote = null, onCosts = null,
                                  output = null, drawn = graph, before = null }) {
  const u = unit ? ` ${unitInText(unit)}` : "";
  const hpu = hoursPerUnit(unit);
  const alike = useMemo(() => alikeGroups(drawn), [drawn]);
  const [ranking, setRanking] = useState(false); // the changes ranked, folded where they aren't about the output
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

  // Blocks set as failed or working on the diagram: said with the number, not only under What to improve.
  const given = setBlocksText(["failed", "working"].flatMap((state) => (result.pinned?.[state] || [])
    .map((id) => ({ label: blockLabel(result, id), pinned: state }))));
  const withSet = given && <><b>{given}</b> · </>;

  // The headline availability and what it's over.
  const { a, over, played, horizonOn, method: headMethod } = headline(result, unit, windowLabel);
  // Down per year from the long-run availability, never a short window's (#1139).
  const downHours = downPerYear({ steady: played?.longRun ? a : steady, hpu });
  const downYear = downHours != null ? downText(downHours, unit) : null;
  const downYearWords = steady != null && over !== "in the long run" ? " in the long run" : "";
  // A simulated window says its own hours down, never a year's.
  const inWindow = played?.window ? downInWindow({ availability: a, window: played.window, hpu }) : null;
  // A window was chosen and its own figure waits to be asked for (a large diagram): said under the long run's, with the way to it.
  const windowDue = !!windowLabel && !safety && !simulatedOnly && !horizonOn && exact?.status === "on_request" && !!onCompute;
  const askExact = (
    <Button size="sm" onClick={onCompute} disabled={busy === "exact"}>{busy === "exact" ? "Calculating…" : "Calculate exact figures"}</Button>
  );
  const noStop = exact?.no_stoppage || null;
  // Over a window, a diagram of one group of alike blocks has its answer in the first rows: the rest is folded, so
  // the chart is in view under it.
  const aside = horizonOn && [...alike.values()][0]?.ids.length === Object.keys(result.importance || {}).length;
  // Blocks that may not start when the window starts (a generator 98% to start): counted once, at its start.
  const starts = startChanceText(exact?.start_chance || result.start_chance);
  // A simulated headline carries its range (the simulation's own interval), beside it, not only in Details.
  const simRange = played?.range || null;

  // The simulation's own estimate, a row of its own beside an exact headline: never its tag on that figure.
  const simRow = simulatedOnly ? null : simulatedWindow(result);
  const simOver = `over the ${fromNow ? "next" : "first"} ${windowWords(result.t_simulation, unit, sameWindow ? windowLabel : null)}`;
  const noDown = hasSim ? noDowntimeText(result.downtime_risk) : null;
  const split = horizonOn && exact.downtime != null ? windowDownUp(exact.window, exact.downtime, unit) : null;
  const weakest = weakestLink(result, alike);
  // Blocks with capacities: what's delivered is the answer, and the hours with any output at all come second.
  const made = safety ? null : outputAnswer(output, { windowed: !!windowLabel && !simulatedOnly, over });
  const spend = runningCost(result.costs, hpu, result.t_simulation);
  // A guaranteed availability in each period (graph.costs.contract): its answer here once
  // simulated; until then why the simulation is needed, or the way to set one.
  const guarantee = Number(graph?.costs?.contract?.target) || null;
  // With capacities it has two answers, on output and on hours: each row says which.
  const capacities = !safety && (!!made || !!result.contract?.output || hasCapacity(graph));
  const met = contractAnswers(result.contract, unit, hpu, { capacities });
  const each = safety ? [] : met.length ? met.map((m) => ({
    label: m.label,
    by: m.by,
    value: m.note ? <span className="text-muted">{m.note}</span>
      : <><b>{m.value}</b><span className="text-muted sm"> {m.detail}</span></>,
  })) : [guarantee && (!hasSim || result.contract_due) ? {
    label: `Periods below ${formatNumber(guarantee, { sig: 4 })}%`,
    value: (
      <>
        <span className="text-muted">
          The average can meet a target while single periods miss it. The simulation counts them{capacities && ", by output and by hours with any output"}.
        </span>
        <SimulationActions {...simulateProps} />
      </>
    ),
  } : !guarantee && onCosts && {
    aside,
    label: capacities ? "Guaranteed output or availability" : "Guaranteed availability",
    value: <Button variant="link" size="sm" onClick={() => onCosts("contract")}>Check a target for each month or period</Button>,
  }];
  let best = null;
  if (top && top.lever) {
    const d = top.lever.effect?.availability;
    const base = top.of === "window" ? exact?.mission_availability : steady;
    if (d != null && Number.isFinite(d)) {
      const yearGain = hpu ? downText(Math.abs(d) * 8760, unit) : null;
      best = (
        <>
          <b>{top.lever.block}</b>: {top.lever.change || top.lever.name}
          {top.lever.mean_moves && `, mean ${meanMovesText(top.lever, unit)}`}{" "}
          <span className="rbd-answer-gain text-muted">
            {d >= 0 ? "+" : "−"}{formatNumber(Math.abs(d) * 100, { sig: 2 })} pp
            {base != null && ` (${pctOf(base, d)} → ${pctOf(base + d, d)}${windowLabel && top.of !== "window" ? " in the long run" : ""})`}
            {yearGain && d > 0 && ` · −${yearGain} downtime/yr`}
          </span>
        </>
      );
    }
  }

  // How the blocks run beside each other changes the figure, so it's said with it.
  const severalBlocks = Object.keys(result.importance || result.per_node || {}).length > 1;
  const caveats = [
    result.common_cause && !result.common_cause.included && result.common_cause.note
      && !(result.warnings || []).includes(result.common_cause.note) ? result.common_cause.note : null,
  ].filter(Boolean);

  // What the figure takes the repairs to do, said beside it: nobody chose it, and it moves the answer most.
  const taken = crewsTaken(result.repair_crews, Object.keys(result.importance || result.per_node || {}).length);
  const crewsRow = taken && { label: "Repair crews", value: <><b>{taken.value}</b><span className="text-muted sm">{result.repair_crews ? ", " : ": "}{taken.note}</span></> };
  const work = crewWork(result.repair_crews, unit);
  const crewRow = work && { label: "Repair work coming in", value: <><b>{work.value}</b> <span className="text-muted sm">{work.note}</span></> };
  // Alike blocks moved all at once are more than one lever's gain.
  const gainLabel = `Largest ${top?.lever?.together ? "" : "single "}gain${capacities ? ", in time with any output" : ""}`;
  const answer = safety ? (
    <SifAnswer
      safety={safety}
      before={beforeRow(before)}
      // The peak comes from the same figures as the PFD(t) chart: shown where the chart is.
      peak={exactOk && (exact.common_cause_included !== false || safety.common_cause_included === false)
        ? peakPfdText(exact.peak_pfd, unit ? unitInText(unit) : "") : null}
    />
  ) : needsSim ? (
    <AnswerCard
      tone="caveat"
      rows={[
        { label: "Exact route", value: <>None for <b>{(result.long_run_method?.blocks || []).join(", ") || "its availability"}</b>: simulation only</> },
        beforeRow(before),
        crewsRow,
        crewRow,
      ]}
      note={plainWhy(result.long_run_method?.reason)}
      action={<SimulationActions {...simulateProps} primary />}
    />
  ) : (
    <AnswerCard
      tone={caveats.length || (result.quick && simulatedOnly) ? "caveat" : "neutral"}
      rows={[
        made && {
          label: "Production availability",
          value: (
            <span className="rbd-answer-big cluster inline-flex items-baseline">
              <b>{made.value}</b>
              <MethodTag method="exact" />
              <span className="text-muted sm">{withSet}{made.of}, {made.over}</span>
            </span>
          ),
        },
        // What the blocks deliver is one answer and the hours another: everything by output, then the hours.
        ...each.filter((r) => made && r?.by === "output"),
        made?.worst && {
          label: "Weakest link, by output",
          value: <><b>{made.worst.label}</b> — {formatChanceSig(made.worst.share, { sig: 2 })} of the output lost</>,
        },
        {
          label: made ? "Availability, any output" : "Availability",
          asked: made ? "" : voteUp(graph),
          value: (
            <span className={`${made ? "" : "rbd-answer-big "}cluster inline-flex items-baseline`}>
              <b>{pctOf(a)}</b>
              {!(result.quick && simulatedOnly) && <MethodTag method={headMethod} />}
              <span className="text-muted sm">
                {!made && withSet}{over}{simRange && <> · {simRange}</>}{downYear && <> · ≈ {downYear} down per year{downYearWords}</>}
                {inWindow != null && <> · ≈ {downText(inWindow, unit)} down in that time</>}
              </span>
              {result.quick && simulatedOnly && <QuickTag />}
            </span>
          ),
        },
        windowDue && {
          label: `Over the ${fromNow ? "next" : "first"} ${windowWords(null, unit, windowLabel)}`,
          value: <>{askExact}<span className="text-muted sm"> Not worked out yet: {formatCount(exact.n_blocks)} blocks take from several seconds to a minute or so.</span></>,
        },
        beforeRow(before),
        crewsRow,
        played?.missing && {
          label: "In the long run",
          value: <span className="text-muted">{played.missing}</span>,
        },
        // Beside an output answer it's a third figure of the hours: with the details then.
        simRow && !made && {
          label: `Simulated ${simOver}`,
          value: (
            <>
              <b>{simRow.value}</b>
              <span className="text-muted sm">{simRow.range && ` ${simRow.range}`}{simRow.runs && ` · ${simRow.runs}`}</span>
              {result.quick && <QuickTag />}
            </>
          ),
        },
        crewRow,
        // Out to the horizon: what the window holds besides its average (exact, so no range).
        horizonOn && exact.expected_failures != null && {
          // The whole system's, not its blocks': with capacities it's only down once nothing is delivered.
          label: `Times the system fails ${over}`,
          value: (
            <>
              <b title={expectedTitle(exact.expected_failures)}>{formatExpected(exact.expected_failures)}</b> expected
              {made && <span className="text-muted sm"> times nothing at all is delivered</span>}
            </>
          ),
        },
        // The chance of no stoppage at all (#936): exact where the structure allows, else why only the simulation gives it.
        horizonOn && noStop?.status === "ok" && {
          label: `No stoppage ${over}`,
          value: (
            <>
              <b title={chanceTitle(noStop.value)}>{chanceText(noStop.value)}</b>
              <span className="text-muted sm"> chance the system doesn&rsquo;t fail at all{noStop.from === "now" ? ", from the blocks\u2019 states now" : ""}</span>
            </>
          ),
        },
        // The simulation counts the windows with no downtime; without one, why it's needed and the way to run it.
        horizonOn && noStop && noStop.status !== "ok" && !noDown && {
          aside,
          label: `No stoppage ${over}`,
          value: (
            <>
              <span className="text-muted">{plainWhy(noStop.reason)}</span>
              {!hasSim && <SimulationActions {...simulateProps} />}
            </>
          ),
        },
        ...each.filter((r) => !(made && r?.by === "output")),
        noDown && noStop?.status !== "ok" && {
          label: `No downtime at all ${simOver}`,
          value: <><b>{noDown.value}</b><span className="text-muted sm"> {noDown.detail}</span></>,
        },
        starts && {
          label: "Starts on demand",
          value: <>{starts.blocks}<span className="text-muted sm"> · {starts.rule}</span></>,
        },
        split && {
          aside,
          label: `Downtime ${over}`,
          value: <><b>{split.down}</b> down, <b>{split.up}</b> up</>,
        },
        horizonOn && steady != null && {
          aside,
          label: "In the long run",
          value: <><b>{pctOf(steady)}</b><span className="text-muted sm"> available once it has settled</span></>,
        },
        spend && {
          label: "Running cost",
          value: (
            <>
              <b>{fmtMoney(spend.rate)}{per(unit)}</b>
              <span className="text-muted sm">
                {spend.over ? ` · mean over the simulated ${windowWords(spend.over, unit)}` : spend.year != null && ` · ≈ ${fmtMoney(spend.year)} a year`}
                {spend.lost != null
                  ? ` · lost production at ${fmtMoney(spend.lost)}${per(unit)} down`
                  : " · lost production not priced"}
                {spend.lost == null && onCosts && <> <Button variant="link" size="sm" onClick={onCosts}>Set what it costs</Button></>}
              </span>
            </>
          ),
        },
        weakest && {
          label: made ? "Weakest link, by downtime" : "Weakest link",
          value: (
            <>
              <b>{weakest.label}</b> — {formatChanceSig(weakest.share, { sig: 2 })} of the system&rsquo;s
              {weakest.simulated ? " simulated" : ""} downtime{weakest.alike ? " each" : ""}
            </>
          ),
        },
        made && !ranking ? null : top?.pending
          ? { label: gainLabel, value: <span className="text-muted">Calculating…</span> }
          : best && { label: gainLabel, value: best },
      ]}
      asideText={[split && `${split.down} down`, steady != null && `${pctOf(steady)} in the long run`].filter(Boolean).join(", ")}
      note={(caveats.length > 0 || severalBlocks) && (
        <>
          {caveats.map((c) => <p key={c}>{c}</p>)}
          {severalBlocks && <p>While one block is down the others keep running, so more than one can be down at once.</p>}
        </>
      )}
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
    made && simRow && { label: `Availability, any output, simulated ${simOver}`, value: [simRow.value, simRow.range, simRow.runs && `· ${simRow.runs}`].filter(Boolean).join(" ") },
    !safety && !simulatedOnly && steady != null && windowLabel && { label: "Long-run availability", value: pctOf(steady) },
    safety && { label: played && !played.longRun ? "Availability (window)" : "Long-run availability", value: pctOf(simulatedOnly ? a : steady) },
    { label: "Unavailability", value: pct3(simulatedOnly ? (a == null ? null : 1 - a) : result.unavailability), raw: simulatedOnly ? a : result.unavailability },
    { label: "Mean up time", value: `${formatNumber(result.mean_up_time)}${u}`, raw: result.mean_up_time, title: basisNote("mean_up_time") },
    { label: "Mean down time", value: `${formatNumber(result.mean_down_time)}${u}`, raw: result.mean_down_time, title: basisNote("mean_down_time") },
    { label: "Failure frequency", value: failureFrequencyText(result.failure_frequency, unit, hoursPerUnit(unit)), raw: result.failure_frequency },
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
    noStop?.status === "ok" && { label: `Chance of no stoppage (${fromNow ? "next" : "first"} ${span})`, value: chanceText(noStop.value) },
    { label: "Expected system failures", value: formatExpected(exact.expected_failures), title: expectedTitle(exact.expected_failures) },
    { label: "Expected system outages", value: formatExpected(exact.expected_outages), title: expectedTitle(exact.expected_outages) },
    { label: "Expected downtime", value: windowDownUp(exact.window, exact.downtime, unit).down },
    exact.cost && { label: "Expected cost", value: formatNumber(exact.cost.mean) },
  ].filter(Boolean) : [];
  const routes = [
    ...Object.entries(exact?.routes || {}).map(([k, r]) => routeLine(k, r, averagedOver(result))),
    ...(safety ? [] : contractRoutes(result.contract, unit, hpu, { capacities })),
  ];

  const tasksChanged = result.simulation_status?.tasks_changed || null;
  const atAnswer = !needsSim && exact?.at_times ? (
    <AtTimeAnswer at={exact.at_times} unit={unit} fromNow={fromNow} safety={!!safety} />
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
          simulated chart, unless the exact ones are there to be asked for (with the crews' queue too
          large to solve, asking gives none). */}
      {exact && !windowDue && !(simulatedOnly && result.repair_crews?.limited && result.long_run_method?.route === "refused") && (exact.status === "on_request" || (exact.status !== "ok" && exact.status !== "simulation_only" && !needsSim && exact.message)) && (
        <Card className="note rbd-exact-note" role="status">
          <p className="m-0">{exact.message}</p>
          {exact.status === "on_request" && onCompute && (
            <div className="rbd-upgrade-actions">
              {askExact}
            </div>
          )}
        </Card>
      )}
      {/* The guarantee's periods first: they're what was asked. Then what the blocks deliver (#122). */}
      <ContractResult result={result} unit={unit} capacities={capacities} />
      {production}
      {/* With capacities the curve is the hours', the second of the two answers. */}
      {made && chart ? <Fold title="Availability over time, any output">{chart}</Fold> : chart}
      {/* Ranked by time with any output, which on a diagram with capacities can name the block that costs the least output. */}
      {!needsSim && improve && (made
        ? <Fold title="What to improve, by time with any output" open={ranking} onToggle={setRanking}>{improve}</Fold>
        : improve)}
      {/* Compare with another design, in view rather than at the foot of Details. */}
      {more}

      <ResultDetails summary={!hasSim && !needsSim && onSimulate ? "Details and simulation" : undefined}>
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
        {!exactOk && <DowntimeBars rows={simPer} title="Simulated share of system downtime" note={SIM_SHARE_NOTE} />}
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
        <DowntimeRisk result={result} unit={unit} />
        {/* Before the simulation runs, the answer card says why it's needed. */}
        <AvailabilityPolicies result={result} showReason={!needsSim} />

        {hasSim ? (
          <div className="rbd-sim">
            <div className="ds-section-h">
              Simulation{result.current_state ? " from now" : ""}
            </div>
            <RbdNextFailure result={result} unit={unit} />
            {exactOk && <DowntimeBars rows={simPer} title="Simulated share of system downtime" note={SIM_SHARE_NOTE} />}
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
              A Monte-Carlo simulation adds the spread of outcomes: the chance of a window with no downtime, downtime per window (its percentiles and the worst 1 in 10),
              criticality indices (which block trips the system, which restores it) and a confidence band.
              {fromNow && " From now, it also gives the time to the next system failure, its mean residual life and its likely cause."}
            </p>
            <SimulationActions {...simulateProps} />
          </div>
        ) : null}

        {routes.length > 0 && (
          <Fold className="rbd-routes text-muted xs" title="How each figure is computed">
            <ul>
              {routes.map((line) => <li key={line.figure}><b>{line.figure}</b>: {line.how}. {line.why}</li>)}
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
