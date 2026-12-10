// RBD calculator tab. Validation is performed on the Builder tab; this tab
// consumes the shared result (``validation`` + ``stale``) and only offers the
// reliability calculation once the diagram is valid (non-analytic nodes such
// as standby are solved by simulation).
import { needsUsageRate } from "../../../unitConvert.js";
import { useEffect, useMemo, useRef, useState } from "react";
import { urlAsk } from "../../../urlAsks.js";
import { Link } from "react-router-dom";
import { analyzeRbd, cancelRbdJob, getActiveRbdJob, getRbdJob, validateRbd } from "../../../api.js";
import { hasSubsystems, placeholderNote } from "../../../rbdPlaceholders.js";
import { missionOnly } from "../../../rbdMission.js";
import { CANCELLED_TEXT, createRunGuard } from "../../../jobCancel.js";
import { pollJob } from "../../../jobPolling.js";
import ValidationPanel from "../../../components/RbdValidation.jsx";
import { graphSignature, resultIsStale } from "../../../rbdSignature.js";
import RbdEmptyState from "../../../components/RbdEmptyState.jsx";
import { diagramGap } from "../../../rbdReadiness.js";
import CovariatesModal from "../../../components/CovariatesModal.jsx";
import { covariatesInUse } from "../../../rbdTvc.js";
import BoundCovariatesModal from "../../../components/BoundCovariatesModal.jsx";
import { boundNodes } from "../../../covariate.js";
import { getBoundBlocks, getRbdAgesNow } from "../../../api.js";
import { prefillAges } from "../../../rbdAgesNow.js";
import AvailabilityCompare from "../../../components/AvailabilityCompare.jsx";
import RbdCompareDesigns from "../../../components/RbdCompareDesigns.jsx";
import RbdProduction from "../../../components/RbdProduction.jsx";
import WhatToImprove from "../../../components/WhatToImprove.jsx";
import { runsPath } from "../../../rbdRuns.js";
import { unitInText } from "../../../components/unitText.js";
import SegmentedControl from "../../../components/ui/SegmentedControl.jsx";
import { formatNumber, roundSig } from "../../../format.js";
import { hoursPerUnit } from "../../../components/rbdModelText.js";
import { RBD_CALCULATED_EVENT, RBD_EVALUATE_AT_EVENT } from "../../../rbdBuilderOps.js";
import { bandDefault } from "../../../rbdCalcText.js";
import { readPercents } from "../../../percentForms.js";
import Field from "../../../components/ui/Field.jsx";
import QuantityInput from "../../../components/ui/QuantityInput.jsx";
import Callout from "../../../components/ui/Callout.jsx";
import { ProLink } from "../../../components/ui/ProPrompt.jsx";
import Reason from "../../../components/ui/Reason.jsx";
import { jobStatusText, savedOn } from "./availabilityText.js";
import { AvailabilityUpgrade } from "./SimulationActions.jsx";
import { AvailabilityView } from "./AvailabilityView.jsx";
import { CovariatesUsed, Results } from "./Results.jsx";
import { AsOfToggle, AsOfPanel, ReliabilityInputs } from "./Inputs.jsx";

// A repairable diagram's two answers (inner views of the Calculator tab): the availability, and the
// reliability, the time to the first system failure.
const VIEWS = [
  { value: "availability", label: "Availability", title: "How much of the time the system is up, with repairs" },
  { value: "reliability", label: "Reliability", title: "How long until the system first goes down, and the chance it runs a time without a stoppage" },
];

// Window presets for a repairable diagram (#311), in hours.
// ``chip`` says the length it uses (FLT-J07: a contract month of 720 h isn't the app's 730 h).
const WINDOW_PRESETS = [
  { id: "month", label: "1 month", chip: "1 month (730 h)", hours: 730 },
  { id: "year", label: "1 year", chip: "1 year (8,760 h)", hours: 8760 },
  { id: "5y", label: "5 years", chip: "5 years (43,800 h)", hours: 43800 },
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
  // The covariate values the shown result was calculated with (ANA-UNC-03).
  const [covUsed, setCovUsed] = useState(null);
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
                       wear: n.data?.model?.kind === "wear" ? { unit: n.data.model.level_unit || "", limit: n.data.model.threshold } : null,
                       // A repairable block on a plain life model (its replacements' life) can have its
                       // unit now judged by a condition and life model.
                       jointNow: !!graph.repairable && !!n.data?.model && !n.data?.duty
                         && !["repairable", "regression", "wear", "degrading"].includes(n.data.model.kind)
                         && !n.data?.covariate_schedules && !n.data?.repair_quality })),
    [graph.nodes, graph.unit, graph.repairable]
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
      else if (st.mode === "joint" && b.jointNow && st.joint) out[b.id] = { joint: st.joint };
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
      const bandSent = bandOn && relView
        ? { level: band.level, b_lives: band.b_lives, times: band.times?.length ? band.times : null }
        : null;
      const res = await analyzeRbd(
        graph,
        tSent,
        cov,
        s,
        // Saved repairable diagrams can be served a saved availability result; a saved
        // non-repairable one keeps the time and band it was calculated with (its shared page
        // and report sections show it at that time).
        {
          rbdId,
          force,
          band: bandSent,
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
      // At a typed time (non-repairable, from new, no "given survived to"): the builder's next save keeps
      // it too, so a calculation made just before the diagram is first saved isn't lost.
      if (!graph.repairable && relView && atUsed != null && !now && s == null) {
        window.dispatchEvent(new CustomEvent(RBD_CALCULATED_EVENT, { detail: { rbdId, evaluate_at: atUsed, band: bandSent } }));
      }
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
      setCovUsed(covariatesInUse(covNodes, covValues));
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
    setPhase("calculating");
    setBusy("simulate");
    const finish = () => {
      setJob(null);
      setBusy(null);
    };
    return pollJob(() => getRbdJob(jobId), (view) => {
      if (view.status === "done") {
        finish();
        // The whole payload: the simulation with the exact figures beside it (kept for the
        // Availability view when the Reliability view is open).
        if (viewRef.current === "availability") setResult(view.result);
        else stash.current.availability = { ...(stash.current.availability || {}), result: view.result };
        setPhase("idle");
        return true;
      }
      if (view.status === "failed") {
        finish();
        setError(view.error || "The calculation failed.");
        setPhase("error");
        return true;
      }
      if (view.status === "cancelled") {
        // Cancelled elsewhere (another tab, the run history).
        finish();
        setCancelNote(CANCELLED_TEXT);
        setPhase("idle");
        return true;
      }
      setJob((prev) => (prev && prev.job_id === jobId ? { ...prev, ...view } : prev));
      return false;
    }, (err) => {
      finish();
      setError(err.status === 404 ? "The calculation was lost — run it again." : err.message);
      setPhase("error");
    });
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
          : result && (stale || dirty)
          ? "Calculate again"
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
        <span className="text-muted">Calculate again to apply your changes.</span>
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
          ...(hpu ? WINDOW_PRESETS.map((w) => ({ value: w.id, label: w.chip })) : []),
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
            {covariatesInUse(covNodes, covValues).text.replace(/^Covariates used: /, "")}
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
            <Field label={graph.safety_function ? "PFD at t" : "Availability at t"}>
              <QuantityInput
                unit={unitWords} chars={8}
                min="0"
                placeholder="a time"
                label={`${graph.safety_function ? "PFD" : "Availability"} at t${unitLabel}`}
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

      {result && !stale && result.kind === "repairable" && covUsed && <CovariatesUsed used={covUsed} />}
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
          covUsed={covUsed}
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
