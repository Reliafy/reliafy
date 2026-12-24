// The diagram on the RBD editor's canvas: its blocks and connections, its settings (unit, kind,
// common-cause groups, costs, crews, mission, conditions), which saved diagram it is, and the
// ways the whole of it is replaced (opened, applied by the assistant or the Design tab, restored
// by Undo).
import { useCallback, useMemo, useRef, useState } from "react";
import { useEdgesState, useNodesState } from "reactflow";
import { normalizeRbdGraph } from "../../../rbdGraph.js";
import { normalizeUnit } from "../../../unitConvert.js";
import { MISSION_KEYS, countedUnits, missionFields } from "../../../rbdMission.js";
import { rbdSaveSnapshot, rbdStepSnapshot } from "../../../rbdSaveState.js";
import { INITIAL_NODES, POLICY_KEYS, TYPE_PREFIX, policyFields } from "./constants.js";

const NEW_NETWORK = { network: { source: "input", target: "output" } };

// ``startsNew``: a new diagram (no id, nothing imported, no model to add); ``startsNetwork``: it's a
// network from the start (the RBDs page's New network). ``fitWhenMeasured``
// fits the view once the blocks just set have sizes (useCanvasView). ``setAutosaveHeld`` holds
// autosave after a design is applied.
export default function useDiagramState({ startsNew, startsNetwork = false, fitWhenMeasured, setAutosaveHeld }) {
  const [nodes, setNodes, onNodesChange] = useNodesState(INITIAL_NODES);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [savedRbdId, setSavedRbdId] = useState(null);
  const [savedRbdName, setSavedRbdName] = useState("");
  const [savedRbdUpdatedAt, setSavedRbdUpdatedAt] = useState(null);
  // Who last changed the diagram, and when ({at, by}: editedOf), for the page's "Last edited".
  const [savedRbdEdited, setSavedRbdEdited] = useState(null);
  // The time the saved diagram was last calculated at (the GET's calc_time), or null.
  const [savedCalcTime, setSavedCalcTime] = useState(null);
  // The saved models its blocks link to, by their names now ({id: name}, the GET's model_names).
  const [linkedModelNames, setLinkedModelNames] = useState({});
  const [savedRbdReadOnly, setSavedRbdReadOnly] = useState(false);
  // A new diagram's times are in hours unless the user says otherwise; it asks
  // once, above the canvas (askUnit), and Diagram settings changes it any time.
  const [rbdUnit, setRbdUnit] = useState(startsNew ? "Hours" : "");
  const [askUnit, setAskUnit] = useState(startsNew);
  // Repairable RBD: a distinct modelling choice — components carry a repair-time
  // distribution and the system is analysed for availability, not reliability.
  const [repairable, setRepairable] = useState(false);
  // Common-cause groups: [{id, members:[nodeId], beta}] — redundant components
  // coupled by a shared failure cause (reliability analysis only).
  const [ccfGroups, setCcfGroups] = useState([]);
  // Diagram-level costs of a repairable diagram (#99): {downtime_rate, horizon}.
  const [diagramCosts, setDiagramCosts] = useState(null);
  // Repair crews, maintenance groups and a safety function (#156, #157):
  // {repair_crews, maintenance_groups, safety_function, target_sil}.
  const [policies, setPolicies] = useState({});
  // The demand the blocks' capacities serve (#122): {demand, unit, period}.
  const [production, setProduction] = useState(null);
  // A phased mission's phases and a network's terminals (#160): {phases, network}.
  const [mission, setMission] = useState(startsNetwork ? NEW_NETWORK : {});
  // The diagram's Use and Environment values, which blocks with covariates left open at their
  // positions take (covariate_binding.py): [{name, role, unit, value}].
  const [conditions, setConditions] = useState([]);
  // What was typed on the Design and Targets tabs (tabSettings.js): kept with the diagram, but no
  // part of what it calculates, so not in costsField.
  const [tabKept, setTabKept] = useState(null);
  const network = !!mission.network;
  // The measures (landings, starts) its phases or missions count: blocks in them need no usage rate.
  const countedMeasures = useMemo(() => countedUnits(mission, normalizeUnit), [mission]);
  // Carried with the diagram wherever the costs are (save, validate, analyse).
  const costsField = useMemo(
    () => ({
      ...(diagramCosts ? { costs: diagramCosts } : {}),
      ...policyFields(policies),
      ...(production ? { production } : {}),
      ...mission,
      ...(conditions.length ? { conditions } : {}),
    }),
    [diagramCosts, policies, production, mission, conditions]
  );
  // The diagram's kind: a block diagram (non-repairable or repairable) or a
  // network. Phases are kept (a network ignores them) so switching back
  // doesn't lose them.
  const setMode = useCallback((v) => {
    setRepairable(v === "repairable");
    setMission((m) => {
      const { network: _n, ...rest } = m;
      return v === "network" ? { ...rest, ...NEW_NETWORK } : rest;
    });
  }, []);
  const idRef = useRef(1);
  // How many times the whole diagram has been replaced by one just opened (or a new one): set with
  // the diagram itself, so the render that has the new diagram is the one that has the new count
  // (useDiagramHistory).
  const [opened, setOpened] = useState(0);
  // Always-current snapshot of the canvas, so the AI assistant can read the
  // live diagram via the bridge without stale-closure issues.
  const liveRef = useRef({ nodes: [], edges: [], unit: "" });
  liveRef.current = { nodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField };
  const newId = useCallback(
    (type) => `${TYPE_PREFIX[type] || "n"}${idRef.current++}`,
    []
  );
  const saveGraph = useMemo(
    () => ({ nodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField, ...(tabKept ? { tab_settings: tabKept } : {}) }),
    [nodes, edges, rbdUnit, repairable, ccfGroups, costsField, tabKept]
  );
  // The diagram as it is now, as a string to compare (what a save keeps).
  // Trying a design on a sample or a view-only diagram isn't a change to it.
  const snapNow = useMemo(() => (savedRbdReadOnly ? rbdStepSnapshot : rbdSaveSnapshot)(saveGraph), [saveGraph, savedRbdReadOnly]);
  const saveGraphRef = useRef(saveGraph);
  saveGraphRef.current = saveGraph;
  // A diagram opened with a change already made to it (a model's "Add to an RBD"): it counts as
  // changed, so autosave keeps the change.
  const changedOnOpenRef = useRef(false);

  // Replace the canvas with a saved graph; bump the id counter past loaded ids.
  const loadGraph = useCallback(
    (graph, id, name, updatedAt = null, readOnly = false, edited = null, modelNames = null, calcTime = null) => {
      // Re-apply the input/output handle sides (and io styling): a saved graph
      // may not carry sourcePosition/targetPosition, so without this React Flow
      // would default the input's handle to the bottom and the output's to the
      // top instead of right/left for the left-to-right flow.
      const loadedNodes = (graph?.nodes || []).map((n) => {
        const base = { ...n, selected: false };
        if (n.type === "input") {
          return { ...base, sourcePosition: "right", deletable: false, className: "rbd-node rbd-io" };
        }
        if (n.type === "output") {
          return { ...base, targetPosition: "left", deletable: false, className: "rbd-node rbd-io" };
        }
        return base;
      });
      const nums = loadedNodes
        .map((n) => parseInt(String(n.id).replace(/^\D+/, ""), 10))
        .filter((x) => !Number.isNaN(x));
      idRef.current = (nums.length ? Math.max(...nums) : 0) + 1;
      setNodes(loadedNodes);
      setEdges(graph?.edges || []);
      setRbdUnit(graph?.unit || "");
      setAskUnit(false);
      setRepairable(!!graph?.repairable);
      setCcfGroups(graph?.ccf_groups || []);
      setDiagramCosts(graph?.costs || null);
      setPolicies(policyFields(graph));
      setProduction(graph?.production || null);
      setMission(missionFields(graph));
      setConditions(graph?.conditions || []);
      setTabKept(graph?.tab_settings || null);
      setSavedRbdId(id);
      setSavedRbdName(name);
      setSavedRbdUpdatedAt(updatedAt);
      setSavedRbdEdited(edited);
      setSavedCalcTime(calcTime);
      setLinkedModelNames(modelNames || {});
      setSavedRbdReadOnly(readOnly);
      setOpened((n) => n + 1);
      fitWhenMeasured(loadedNodes);
    },
    [setNodes, setEdges, fitWhenMeasured]
  );

  const _newRbd = useCallback(() => {
    idRef.current = 1;
    setNodes(INITIAL_NODES);
    setEdges([]);
    setRbdUnit("Hours");
    setAskUnit(true);
    setRepairable(false);
    setCcfGroups([]);
    setDiagramCosts(null);
    setPolicies({});
    setProduction(null);
    setMission({});
    setConditions([]);
    setTabKept(null);
    setSavedRbdId(null);
    setSavedRbdName("");
    setSavedRbdUpdatedAt(null);
    setSavedRbdEdited(null);
    setSavedCalcTime(null);
    setSavedRbdReadOnly(false);
    setOpened((n) => n + 1);
    fitWhenMeasured(INITIAL_NODES);
  }, [setNodes, setEdges, fitWhenMeasured]);

  // Replace the canvas with an assistant-provided graph: normalise it (handles,
  // edge styling, non-repairable models) and lay it out left-to-right, then keep the new
  // id counter clear of any ids it introduced.
  const applyGraph = useCallback((graph) => {
    const norm = normalizeRbdGraph(graph);
    const nums = norm.nodes
      .map((n) => parseInt(String(n.id).replace(/^\D+/, ""), 10))
      .filter((x) => !Number.isNaN(x));
    idRef.current = Math.max(idRef.current, (nums.length ? Math.max(...nums) : 0) + 1);
    setNodes(norm.nodes);
    setEdges(norm.edges);
    if (graph.unit != null) setRbdUnit(graph.unit);
    setAskUnit(false);
    if (graph.repairable != null) setRepairable(!!graph.repairable);
    if (graph.ccf_groups != null) setCcfGroups(graph.ccf_groups);
    if (graph.costs !== undefined) setDiagramCosts(graph.costs || null);
    if (POLICY_KEYS.some((k) => graph[k] !== undefined)) setPolicies(policyFields(graph));
    if (graph.production !== undefined) setProduction(graph.production || null);
    if (graph.conditions !== undefined) setConditions(graph.conditions || []);
    if (graph.tab_settings !== undefined) setTabKept(graph.tab_settings || null);
    if (MISSION_KEYS.some((k) => graph[k] !== undefined)) setMission(missionFields(graph));
    fitWhenMeasured(norm.nodes);
  }, [setNodes, setEdges, fitWhenMeasured]);

  // Undo and Redo: put the canvas back as it was at a step (the blocks, connections and the
  // diagram's settings), leaving which diagram is open, and its name, alone. An edit not yet
  // counted as a step (within the moment after it) is counted first.
  const restoreGraph = useCallback((g) => {
    setNodes((g.nodes || []).map((n) => (n.selected ? { ...n, selected: false } : n)));
    setEdges(g.edges || []);
    setRbdUnit(g.unit || "");
    setRepairable(!!g.repairable);
    setCcfGroups(g.ccf_groups || []);
    setDiagramCosts(g.costs || null);
    setPolicies(policyFields(g));
    setProduction(g.production || null);
    setMission(missionFields(g));
    setConditions(g.conditions || []);
  }, [setNodes, setEdges]);

  // Put a redundancy design (Design tab) on the canvas as it is — unsaved, and
  // keeping the user's layout — clearing the id counter past any new ids.
  // "Apply to diagram" (Design tab): drawn for review, nothing saved. Autosave waits for the
  // user's Save or Save as new, so the saved diagram (and a revision kept under its name) stays.
  const applyDesign = useCallback((graph) => {
    setAutosaveHeld(true);
    const nums = graph.nodes
      .map((n) => parseInt(String(n.id).replace(/^\D+/, ""), 10))
      .filter((x) => !Number.isNaN(x));
    idRef.current = Math.max(idRef.current, (nums.length ? Math.max(...nums) : 0) + 1);
    setNodes(graph.nodes);
    setEdges(graph.edges);
    // A common-cause member's copies join its group (and Undo restores it).
    if (graph.ccf_groups != null) setCcfGroups(graph.ccf_groups);
  }, [setNodes, setEdges, setAutosaveHeld]);

  // The toolbar's Safety function switch (#298): on, the diagram is a
  // repairable safety function (its results lead with PFDavg and the SIL);
  // off, it isn't, and its target SIL goes with it.
  const setSafety = useCallback((on) => {
    setPolicies((p) => policyFields({ ...p, safety_function: on || null, target_sil: on ? p.target_sil : null }));
    if (on) {
      setRepairable(true);
      // A safety function is a block diagram, never a network (#160).
      setMission(({ network: _n, ...rest }) => rest);
    }
  }, []);

  return {
    nodes, setNodes, onNodesChange, edges, setEdges, onEdgesChange,
    savedRbdId, setSavedRbdId, savedRbdName, setSavedRbdName, savedRbdUpdatedAt, setSavedRbdUpdatedAt,
    savedRbdEdited, setSavedRbdEdited, savedCalcTime, linkedModelNames,
    savedRbdReadOnly, setSavedRbdReadOnly,
    rbdUnit, setRbdUnit, askUnit, setAskUnit, repairable, setRepairable, ccfGroups, setCcfGroups,
    diagramCosts, setDiagramCosts, policies, setPolicies, production, setProduction, mission, setMission,
    conditions, setConditions, tabKept, setTabKept, network, countedMeasures, costsField, setMode, setSafety,
    idRef, newId, opened, changedOnOpenRef, liveRef, saveGraph, snapNow, saveGraphRef,
    loadGraph, applyGraph, restoreGraph, applyDesign,
  };
}
