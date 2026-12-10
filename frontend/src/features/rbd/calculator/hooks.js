// The calculator's reads from the server that follow the diagram rather than a press of
// Calculate: the placeholder count, what bound covariates still need, the blocks' ages from the
// tree, and a simulation job in flight (polled through jobPolling.js).
import { useEffect, useMemo, useRef, useState } from "react";
import { getActiveRbdJob, getBoundBlocks, getRbdAgesNow, getRbdJob, validateRbd } from "../../../api.js";
import { hasSubsystems, placeholderNote } from "../../../rbdPlaceholders.js";
import { CANCELLED_TEXT } from "../../../jobCancel.js";
import { pollJob } from "../../../jobPolling.js";
import { boundNodes } from "../../../covariate.js";
import { prefillAges } from "../../../rbdAgesNow.js";

// Blocks whose non-repairable model is a guessed starting point (the assistant marks
// them placeholder:true). The numbers run fine; the results just aren't real.
// Counted through every sub-system by the server (the diagram's check); until it has checked
// a diagram with sub-systems, the count is asked for here (W2: never "1 placeholder" for 27).
export function usePlaceholderNote({ graph, graphSig, validation }) {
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
  return useMemo(
    () => placeholderNote(graph, validation?.placeholder_blocks || (heldTally?.sig === graphSig ? heldTally.held : null)),
    [graph, validation, heldTally, graphSig]
  );
}

// Blocks whose covariates were left open at their positions (NSWC-11, ALT, PH): what each still
// needs, from the server, so the calculator says which blocks need what before it runs.
export function useBoundNeeds(graph) {
  const bound = useMemo(() => boundNodes(graph), [graph]);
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
  return { bound, boundNeeds };
}

// "As of now" on a diagram saved from (or linked to) the tree: read each block's age from the
// item fitted at its position, fill the blocks not set yet, and say where each came from (or why
// a block has none). Without the tree (a hand-drawn diagram, Maintenance off) nothing changes.
// Returns {sources: {nodeId: {text, missing?, guessed?}}, note}.
// ``setBlockStates`` is the calculator's state setter (stable, so listing it changes nothing).
export function useTreeAges({ asOf, rbdId, graph, graphSig, stateBlocks, setBlockStates }) {
  const [treeAges, setTreeAges] = useState({ sources: {}, note: null });
  const graphRef = useRef(graph);
  graphRef.current = graph;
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
  }, [asOf, rbdId, graphSig, setBlockStates]);
  return treeAges;
}

// A simulation job in flight. Poll it until it finishes: survives transient network
// errors (keeps trying, more slowly); gives up after a run of failures. And after a reload,
// pick up this diagram's simulation if one is still running.
// ``viewRef`` holds the view open now and ``stash`` each view's kept result (the calculator's own
// refs); the setters are its state setters. All are stable, so listing them in the effects changes
// nothing: the poll still restarts only when the job's id changes.
export function useSimulationJob({ job, setJob, rbdId, repairable, viewRef, stash, setPhase, setBusy, setResult, setError, setCancelNote }) {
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
  }, [jobId, setJob, setPhase, setBusy, setResult, setError, setCancelNote, viewRef, stash]);

  // After a reload, pick up this diagram's simulation if one is still in flight.
  const resumed = useRef(null);
  useEffect(() => {
    if (!rbdId || !repairable || resumed.current === rbdId) return;
    resumed.current = rbdId;
    getActiveRbdJob(rbdId)
      .then(({ job: active }) => {
        if (active && (active.status === "queued" || active.status === "running")) setJob(active);
      })
      .catch(() => {}); // nothing to resume
  }, [rbdId, repairable, setJob]);
}
