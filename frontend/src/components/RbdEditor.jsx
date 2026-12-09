import { useUnsavedSignal } from "../useUnsavedSignal.js";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import useMenuDismiss from "./useMenuDismiss.js";
import RowMenu from "./RowMenu.jsx";
import { buildMenu } from "../menuStandard.js";
import { Link, useNavigate } from "react-router-dom";
import { CloseIcon } from "./icons.jsx";
import ReactFlow, {
  Background,
  Controls,
  MiniMap,
  Panel,
  ReactFlowProvider,
  addEdge,
  useReactFlow,
  useEdgesState,
  useNodesState,
  MarkerType,
} from "reactflow";
import "reactflow/dist/style.css";
import LifeModelModal from "./LifeModelModal.jsx";
import CcfModal from "./CcfModal.jsx";
import { ccfOverlap, ccfOverlapNotice, chipValue, groupSummary, groupWith } from "../ccfModels.js";
import KNodeModal from "./KNodeModal.jsx";
import CountModal from "./CountModal.jsx";
import StandbyModal from "./StandbyModal.jsx";
import LoadShareModal from "./LoadShareModal.jsx";
import Select from "./Select.jsx";
import FormModal from "./ui/FormModal.jsx";
import SubsystemModal from "./SubsystemModal.jsx";
import RbdSaveModal from "./RbdSaveModal.jsx";
import RbdCalculator from "./RbdCalculator.jsx";
import RbdFaultTree from "./RbdFaultTree.jsx";
import RbdDesignPanel from "./RbdDesignPanel.jsx";
import RbdTargets from "./RbdTargets.jsx";
import RbdCostsModal from "./RbdCostsModal.jsx";
import RbdCrewsModal from "./RbdCrewsModal.jsx";
import RbdMaintenancePlan from "./RbdMaintenancePlan.jsx";
import { applyBlockExtras } from "./RbdBlockCosts.jsx";
import ValidationPanel, { emptyStatus, graphSignature } from "./RbdValidation.jsx";
import {
  saveRbd, renameRbd, getRbd, validateRbd, expandRbdSubsystems, downloadRbdPython, PYTHON_EXPORT_TIP, downloadRbdJson, JSON_EXPORT_TIP,
} from "../api.js";
import { registerRbdCanvas } from "../rbdBridge.js";
import { normalizeRbdGraph } from "../rbdGraph.js";
import { isRepeat, makeRepeat, markSeparate, originalId, promoteRepeats, turnIntoRepeat } from "../rbdRepeats.js";
import { markAllNeeded } from "../rbdWarnings.js";
// The node components (and the contexts they read) live in RbdNodes.jsx so
// the public read-only view renders the very same blocks.
import {
  BLOCK_TYPES,
  ComponentNode,
  KNode,
  RbdCcfContext,
  RbdCountedContext,
  RbdRenameContext,
  RbdVoteFixContext,
  RbdRepairableContext,
  RbdUnitContext,
  StructureNode,
} from "./RbdNodes.jsx";
import { clampNote, clampVotes, inputCounts } from "../rbdVotes.js";
import { lazy, Suspense } from "react";
import { unitInText } from "./unitText.js";
import { normalizeUnit } from "../unitConvert.js";
import Chip from "./ui/Chip.jsx";
import Toast from "./ui/Toast.jsx";
import Switch from "./ui/Switch.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import { useConfirm } from "./ConfirmProvider.jsx";
import { saveEditorPrefs, useEditorPrefs } from "../editorPrefs.js";
import { createAutosaver, leaveLosesChanges, unloadAction, savePending } from "../rbdAutosave.js";
import { canRedo, canUndo, emptyHistory, historyKey, recordHistory, redoHistory, resetHistory, undoHistory } from "../rbdHistory.js";
import { formatNumber, formatPercent } from "../format.js";
import {
  RBD_CALCULATED_EVENT, RBD_EVALUATE_AT_EVENT, STEP_Y, addParallelPair, allInstant, bridgeEdges, chainPairs, clearSpot, copyForAlongside, gatherable, inPlaceItems, insertAfter, insertAlongside, insertOnEdge, setInstantRepair, trackSelection, unwiredBlocks, wireNewBlock, wrapInStandby, onParallelPaths, blockName, connectMenuItems, connectTargets, splitIdentical,
} from "../rbdBuilderOps.js";
// Phased missions and undirected networks (#160).
import RbdPhasesPane from "./RbdPhasesPane.jsx";
import usePhone from "../usePhone.js";
import RbdPhasesResult from "./RbdPhasesResult.jsx";
import RbdRepairAvailability from "./RbdRepairAvailability.jsx";
import RbdNetworkPanel, { NetworkOnlyNote } from "./RbdNetworkPanel.jsx";
import { MISSION_KEYS, countedUnits, missionFields, undirectedEdges } from "../rbdMission.js";
import { graphWithModel, plainName } from "../modelNext.js";
import Tabs from "./ui/Tabs.jsx";
import { TipButton, TipText, useTip } from "./ui/Tip.jsx";
import useFullScreen from "./useFullScreen.js";
import FullScreenButton from "./FullScreenButton.jsx";
import { hasOpenLayer, isFullScreenKey, isTyping } from "../fullScreen.js";
import { autosaveActive, rbdDirty, rbdSaveSnapshot, rbdSaveStatus } from "../rbdSaveState.js";
import { builderWidthClass } from "../rbdEditorLayout.js";
import { applyTreePlan, treeGraph, treeKey, treePositionPath, treeRow } from "../rbdTreePlan.js";
import { getRbdTreePlan } from "../api.js";
import { useRoles } from "../RolesProvider.jsx";
import Loading from "./ui/Loading.jsx";
import { choiceAsk } from "../urlAsks.js";
import { cardClass } from "./ui/Card.jsx";
import IconButton from "./ui/IconButton.jsx";

// The "Outage history" tab (an observed-history import and charts) loads on
// first open, so the builder's own bundle doesn't carry it.
const OutageHistory = lazy(() => import("./OutageHistory.jsx"));
// ?tab=<id> (the MCP tools' links: outages; a scripted demonstration's: calc, tree…) opens the
// builder on that tab (urlAsks.js).
const URL_TABS = ["builder", "calc", "tree", "design", "targets", "outages"];
const initialTab = () => choiceAsk("tab", URL_TABS, "builder");
// The result tabs; on a phone the row scrolls, with a cue on the hidden side.
const RBD_TABS = [
  { id: "builder", label: "Builder" },
  { id: "calc", label: "Calculator", wt: "rbd-tab-calc" },
  { id: "tree", label: "Fault tree" },
  { id: "design", label: "Design", title: "How many copies of each block: most reliable within a budget, or cheapest to reach a target" },
  { id: "targets", label: "Targets", title: "What each block needs for the system to meet a target" },
  { id: "outages", label: "Outage history" },
];

const TIME_UNITS = [
  "Seconds",
  "Minutes",
  "Hours",
  "Days",
  "Weeks",
  "Months",
  "Years",
  "Cycles",
];

// Short id prefixes per node type (ids stay unique via a shared counter).
const TYPE_PREFIX = {
  component: "c",
  knode: "k",
  standby: "sb",
  loadshare: "ls",
  series: "sr",
  parallel: "pl",
  subsystem: "ss",
};

// Left-to-right reliability block diagram. Fixed input/output nodes; the user
// adds component blocks between them, connects them, and deletes nodes/edges.
const HORIZONTAL = { sourcePosition: "right", targetPosition: "left" };

const COL_GAP = 280;
const ROW_GAP = 150;

// Tidy left-to-right layered layout: each node's column is its longest path
// from the inputs (series spread across columns); nodes sharing a column
// (parallel branches) are stacked and vertically centred. Input is pinned to
// the first column, Output to the last.
function autoLayoutNodes(nodes, edges) {
  const ids = new Set(nodes.map((n) => n.id));
  const indeg = new Map(nodes.map((n) => [n.id, 0]));
  const adj = new Map(nodes.map((n) => [n.id, []]));
  for (const e of edges) {
    if (!ids.has(e.source) || !ids.has(e.target)) continue;
    adj.get(e.source).push(e.target);
    indeg.set(e.target, indeg.get(e.target) + 1);
  }

  // Longest-path layering via Kahn's algorithm.
  const rank = new Map();
  const remaining = new Map(indeg);
  const queue = [];
  for (const n of nodes) {
    if (remaining.get(n.id) === 0) {
      rank.set(n.id, 0);
      queue.push(n.id);
    }
  }
  while (queue.length) {
    const id = queue.shift();
    const r = rank.get(id) ?? 0;
    for (const t of adj.get(id)) {
      rank.set(t, Math.max(rank.get(t) ?? 0, r + 1));
      remaining.set(t, remaining.get(t) - 1);
      if (remaining.get(t) === 0) queue.push(t);
    }
  }
  for (const n of nodes) if (!rank.has(n.id)) rank.set(n.id, 0); // cycles fallback

  let maxRank = 0;
  for (const v of rank.values()) maxRank = Math.max(maxRank, v);
  if (ids.has("input")) rank.set("input", 0);
  if (ids.has("output")) rank.set("output", Math.max(maxRank, 1));
  maxRank = 0;
  for (const v of rank.values()) maxRank = Math.max(maxRank, v);

  const cols = new Map();
  for (const n of nodes) {
    const r = rank.get(n.id);
    if (!cols.has(r)) cols.set(r, []);
    cols.get(r).push(n);
  }

  const out = [];
  for (const [r, list] of cols) {
    list.sort(
      (a, b) => (a.position?.y ?? 0) - (b.position?.y ?? 0) || a.id.localeCompare(b.id)
    );
    const m = list.length;
    list.forEach((n, i) => {
      out.push({
        ...n,
        position: { x: r * COL_GAP, y: (i - (m - 1) / 2) * ROW_GAP },
      });
    });
  }
  return out;
}

const INITIAL_NODES = [
  {
    id: "input",
    type: "input",
    data: { label: "Input" },
    position: { x: 0, y: 120 },
    deletable: false,
    sourcePosition: "right",
    className: "rbd-node rbd-io",
  },
  {
    id: "output",
    type: "output",
    data: { label: "Output" },
    position: { x: 520, y: 120 },
    deletable: false,
    targetPosition: "left",
    className: "rbd-node rbd-io",
  },
];

const EDGE_OPTIONS = {
  type: "smoothstep",
  markerEnd: { type: MarkerType.ArrowClosed, width: 18, height: 18 },
};

// Fitting the view fills the canvas's width (block text is sized to read at
// about 0.55), never zooms a small diagram past 0.75 (where block text is the
// page's size), and never zooms out so far that the text is unreadable: past
// that a large diagram is a pan away.
const FIT_OPTIONS = { padding: 0.02, minZoom: 0.45, maxZoom: 0.75, duration: 300 };
// On a phone the whole diagram fits on load, however small that makes it: a
// diagram cut off at both edges looks broken, and a pinch zooms in. The same
// in a pane beside the tree (``whole``), which is narrow at any screen width.
const PHONE_CANVAS = 600;
function fitOptionsFor(width, whole = false) {
  return whole || (width && width <= PHONE_CANVAS) ? { ...FIT_OPTIONS, minZoom: 0.2 } : FIT_OPTIONS;
}
// The sized canvas (see sizeCanvas): its least height (the unsized canvas's
// own) and the frame below it (the page's bottom padding).
const CANVAS_MIN = 440;
// The Common-cause group button's "?": what it does, and that nothing changes until a group is made.
export const CCF_TIP = "Optional. Couples the selected redundant blocks by a shared cause, so they can fail together "
  + "(the β-factor model). Nothing changes until you make a group. The Common-cause groups guide has the detail.";
const FRAME_BOTTOM = 20;

// A repairable diagram's crews, groups and safety settings (#156, #157): the
// graph keys that are set.
const POLICY_KEYS = ["repair_crews", "maintenance_groups", "safety_function", "target_sil"];
function policyFields(policies) {
  const out = {};
  for (const k of POLICY_KEYS) if (policies?.[k]) out[k] = policies[k];
  return out;
}

// A toolbar dropdown (#314): the trigger, and a menu of .ovm-item buttons that
// closes like every menu (useMenuDismiss) or on choosing an item. Items stay mounted.
// ``look``: the trigger's button classes ("secondary sm", or "sm" for the primary, "ghost sm").
function ToolbarMenu({ label, title, aria, caret = true, className = "", wt, look = "secondary sm", triggerRef, children }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  const close = useCallback(() => setOpen(false), []);
  useMenuDismiss(open, close, ref);
  return (
    <div className={"ovm rbd-tb-menu " + className} ref={ref} data-wt={wt}>
      <button
        ref={triggerRef}
        type="button"
        className={look + " rbd-tb-trigger"}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={aria}
        title={title}
        onClick={() => setOpen((o) => !o)}
      >
        {label}{caret && <span className="rbd-tb-caret"><Caret /></span>}
      </button>
      <div
        className="ovm-menu"
        hidden={!open}
        onClick={(e) => { if (e.target.closest(".ovm-item")) setOpen(false); }}
      >
        {children}
      </div>
    </div>
  );
}

const Caret = () => (
  <svg viewBox="0 0 12 12" width="10" height="10" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
    <path d="M2.5 4.5 6 8l3.5-3.5" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);

// The save status's icon: a tick (saved), a pulsing dot (saving), a warning (couldn't save) or a dot.
function SaveIcon({ kind }) {
  // Saved is a cloud with a tick, not a bare tick: beside the check's ✓ (Valid) on a phone, where
  // both show their icon alone, two ticks side by side read as one thing said twice.
  if (kind === "saved") {
    return (
      <svg className="rbd-save-icon" viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4.6 12.5h7a2.9 2.9 0 0 0 .4-5.8A4 4 0 0 0 4.3 6 3.3 3.3 0 0 0 4.6 12.5Z" /><path d="m6.2 9.2 1.4 1.4 2.6-2.7" /></svg>
    );
  }
  if (kind === "warn") {
    return (
      <svg className="rbd-save-icon" viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M8 2.2 14.2 13H1.8L8 2.2Z" /><path d="M8 6.5v3M8 11.4v.1" /></svg>
    );
  }
  if (kind === "saving") return <span className="rbd-save-dot is-busy" aria-hidden="true" />;
  return <span className="rbd-save-dot" aria-hidden="true" />;
}

const MoreIcon = () => (
  <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor" aria-hidden="true">
    <circle cx="5" cy="12" r="1.8" /><circle cx="12" cy="12" r="1.8" /><circle cx="19" cy="12" r="1.8" />
  </svg>
);

// Keep an open popover inside the window (a phone's toolbar wraps, so a trigger can sit
// anywhere along the row).
function useKeepOnScreen(open, popRef) {
  useLayoutEffect(() => {
    const el = popRef.current;
    if (!open || !el) return;
    el.style.transform = "";
    const { left, right } = el.getBoundingClientRect();
    const gap = 12;
    const shift = left < gap ? gap - left : right > window.innerWidth - gap ? window.innerWidth - gap - right : 0;
    if (shift) el.style.transform = `translateX(${Math.round(shift)}px)`;
  }, [open, popRef]);
}

// Validation runs by itself a moment after each change (#314): the toolbar shows its answer as
// a chip, "✓ Valid", "! 1 warning" or "✕ 2 problems", toned by the worst item, that opens the
// full check. It never stops a save: a half-built diagram saves as it is and the chip says
// what's left to do.
function ValidationStatus({ validation, stale, validating, onValidate, onOpenBlock = null, onMakeRepeat = null,
                           onSeparate = null, onAllNeeded = null }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  const close = useCallback(() => setOpen(false), []);
  useMenuDismiss(open, close, ref);
  const popRef = useRef(null);
  useKeepOnScreen(open, popRef);

  if (validating || !validation || stale) {
    return (
      <span className="rbd-valid-toggle is-checking" role="status" title="Checking the diagram after your change">
        <span className="rbd-valid-icon" aria-hidden="true">…</span>
        <span className="rbd-valid-text">Checking…</span>
      </span>
    );
  }
  const errors = validation.errors?.length || 0;
  const warnings = validation.warnings?.length || 0;
  const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
  // [tone, icon, words, the count that stays beside the icon on a phone, the accessible name]
  const [tone, icon, text, count, name] = validation.empty
    ? ["todo", emptyStatus(validation).icon, emptyStatus(validation).text, null, emptyStatus(validation).text]
    : !validation.valid
    ? ["bad", "✕", errors ? plural(errors, "problem") : "Not valid", errors || null, errors ? plural(errors, "problem") : "Diagram not valid"]
    : warnings
    ? ["caveat", "!", plural(warnings, "warning"), warnings, plural(warnings, "warning")]
    : ["ok", "✓", "Valid", null, "Diagram valid"];
  return (
    <div className="ovm rbd-tb-menu rbd-valid-menu" ref={ref}>
      <button
        type="button"
        className={`rbd-valid-toggle is-${tone}`}
        aria-expanded={open}
        aria-haspopup="dialog"
        aria-label={name}
        title={`${name}: click for the list`}
        onClick={() => setOpen((o) => !o)}
      >
        <span className="rbd-valid-icon" aria-hidden="true">{icon}</span>
        {count != null ? (
          <>
            <span className="rbd-valid-count" aria-hidden="true">{count}</span>
            <span className="rbd-valid-text" aria-hidden="true">{text.replace(/^\d+/, "")}</span>
          </>
        ) : (
          <span className="rbd-valid-text" aria-hidden="true">{text}</span>
        )}
        <span className="rbd-tb-caret"><Caret /></span>
      </button>
      <div className="ovm-menu rbd-valid-pop" hidden={!open} ref={popRef}>
        <ValidationPanel validation={validation} stale={false} onMakeRepeat={onMakeRepeat} onSeparate={onSeparate} onAllNeeded={onAllNeeded}
          onOpenBlock={onOpenBlock ? (id) => { setOpen(false); onOpenBlock(id); } : null} />
        <button type="button" className="secondary sm" onClick={() => onValidate()}>
          Check again
        </button>
      </div>
    </div>
  );
}

const UndoIcon = () => (
  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M9 14 4 9l5-5" /><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11" />
  </svg>
);
const RedoIcon = () => (
  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="m15 14 5-5-5-5" /><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13" />
  </svg>
);
const SlidersIcon = () => (
  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M4 7h10M18 7h2M4 17h4M12 17h8" /><circle cx="16" cy="7" r="2" /><circle cx="10" cy="17" r="2" />
  </svg>
);
const KIND_OPTIONS = [
  { value: "non", label: "Non-repairable", title: "Reliability over time: blocks fail and stay failed" },
  { value: "repairable", label: "Repairable", title: "Availability (uptime): every block also needs a repair time" },
  { value: "network", label: "Network", title: "Connections work both ways: whether two points stay connected" },
];
const KIND_HELP = {
  non: "Analyses reliability over time: a block that fails stays failed.",
  repairable: "Analyses availability (uptime): every block also needs a repair time.",
  network: "Connections work both ways: analyses whether Input and Output stay connected.",
};

// The diagram's own settings (its properties, not actions), in one popover off the toolbar:
// the time unit, the kind, Safety function and, on a repairable diagram, the Maintenance plan
// table. The trigger says what they are now ("Hours · Repairable").
function DiagramSettings({ unit, onUnit, kind, onKind, network, safety, onSafety, sil, onSil, repairable, planOpen, onPlan }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  const popRef = useRef(null);
  const close = useCallback(() => setOpen(false), []);
  // Typing in it: only a click outside or Escape closes it, not the mouse drifting away.
  useMenuDismiss(open, close, ref, { leavePx: Infinity });
  useKeepOnScreen(open, popRef);
  const kindLabel = KIND_OPTIONS.find((o) => o.value === kind)?.label || "";
  const summary = [unit || "No unit", kindLabel, safety ? "Safety function" : null].filter(Boolean).join(" · ");
  return (
    <div className="ovm rbd-tb-menu rbd-settings-menu" ref={ref}>
      <button
        type="button"
        className="secondary sm rbd-tb-trigger rbd-settings-trigger"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={`Diagram settings: ${summary}`}
        title="Diagram settings: time unit, kind, safety function"
        onClick={() => setOpen((o) => !o)}
      >
        <SlidersIcon />
        <span className="rbd-settings-summary">{summary}</span>
        <span className="rbd-tb-caret"><Caret /></span>
      </button>
      <div className="ovm-menu rbd-settings-pop" hidden={!open} ref={popRef} role="dialog" aria-label="Diagram settings">
        <Field label="Time unit" help="The unit every block's times are in: pick one from the list (Hours, Days, Years, Cycles…) or type your own.">
          <TextInput className="rbd-unit-input" list="rbd-time-units" placeholder="e.g. Hours" value={unit}
                     onChange={(e) => onUnit(e.target.value)} />
        </Field>
        <Field as="fieldset" label="Kind" help={KIND_HELP[kind]}>
          <ChoiceChips label="Diagram kind" options={KIND_OPTIONS} value={kind} onChange={(v) => v && onKind(v)} />
        </Field>
        {!network && (
          <div className="cluster">
            <Switch
              className="rbd-safety-switch"
              checked={safety}
              onChange={onSafety}
              label="Safety function"
              title="A safety instrumented function (IEC 61511): its results lead with PFDavg and the SIL band. Turning it on makes the diagram repairable."
            />
            {safety && (
              <Chip onClick={() => { setOpen(false); onSil(); }} title="The SIL this function must meet. Click to change it.">
                {sil ? `Target SIL ${sil}` : "Set a target SIL"}
              </Chip>
            )}
          </div>
        )}
        {repairable && (
          <div className="cluster" data-wt="rbd-plan-chip">
            <Switch
              checked={planOpen}
              onChange={(on) => onPlan(on)}
              label="Show the maintenance plan"
              title="Every block's planned work and running share in one table, under the diagram"
            />
          </div>
        )}
      </div>
    </div>
  );
}

// Shared samples are stored with a "(sample)" suffix; the header says so with a chip.
export const SAMPLE_SUFFIX = /\s*\(sample\)\s*$/i;

function Builder({ rbdId, imported, embedded = false, pane = null, onSaved, onMeta, onTab, onDirty, onDraft = null, addModel = null, onModelAdded, onLoadError }) {
  const [nodes, setNodes, onNodesChange] = useNodesState(INITIAL_NODES);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [menu, setMenu] = useState(null); // { kind, x, y, flow?, id? }
  const [connectHint, setConnectHint] = useState(""); // transient note from the C shortcut
  const [ccfListOpen, setCcfListOpen] = useState(false);
  const [modal, setModal] = useState(null); // 'lifemodel'|'knode'|'count'|...|null
  const [modalNodeId, setModalNodeId] = useState(null);
  const [connectFrom, setConnectFrom] = useState(null); // Connect to › Another block…: the block the line starts at
  const [knodeCtx, setKnodeCtx] = useState(null); // { mode, flowPos?, nodeId?, n, k }
  const [countCtx, setCountCtx] = useState(null); // { nodeId, kind, label, n }
  const [standbyCtx, setStandbyCtx] = useState(null); // node data for the modal
  const [loadshareCtx, setLoadshareCtx] = useState(null); // load-sharing node data
  const [subsystemNodeId, setSubsystemNodeId] = useState(null);
  const [savedRbdId, setSavedRbdId] = useState(null);
  const [savedRbdName, setSavedRbdName] = useState("");
  const [savedRbdUpdatedAt, setSavedRbdUpdatedAt] = useState(null);
  const [savedRbdReadOnly, setSavedRbdReadOnly] = useState(false);
  // A new diagram's times are in hours unless the user says otherwise; it asks
  // once, above the canvas (askUnit), and Diagram settings changes it any time.
  const startsNew = !rbdId && !imported?.graph && !addModel;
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
  // The calculator's As of now (blocks' states), for the phased mission beside it.
  const [asOfState, setAsOfState] = useState(null);
  // A phased mission's phases and a network's terminals (#160): {phases, network}.
  const [mission, setMission] = useState({});
  // The diagram's Use and Environment values, which blocks with covariates left open at their
  // positions take (covariate_binding.py): [{name, role, unit, value}].
  const [conditions, setConditions] = useState([]);
  // The Calculator's "Evaluate at t" (null until it has one): the fault tree opens at the same time.
  const [calcTime, setCalcTime] = useState(null);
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
      return v === "network" ? { ...rest, network: { source: "input", target: "output" } } : rest;
    });
  }, []);
  const [ccfCtx, setCcfCtx] = useState(null); // { members, beta, groupId? } for the modal
  // ?tab=outages is the page's: in the Explorer, ?tab= is the Explorer's own.
  // The Maintenance plan (repairable): a table under the canvas, the one place planned work is edited.
  const [planOpen, setPlanOpen] = useState(false);
  // The Phased mission pane, beside the canvas (a sheet on a phone): the diagram stays in view, and
  // editable, while each phase's blocks are picked.
  const [phasesOpen, setPhasesOpen] = useState(false);
  const phone = usePhone();
  const [tab, setTab] = useState(() => (embedded ? "builder" : initialTab())); // 'builder' | 'calc' | 'tree' | 'design' | 'targets' | 'outages'
  // The canvas fills the frame; the result tabs scroll with the page (#311).
  useEffect(() => { onTab?.(tab); }, [onTab, tab]);
  // A tab's empty state (#271) sends the user back to the canvas — or, on a
  // read-only diagram, to save a copy (or, unsaved, to save it): the dialog
  // opens over the Builder.
  const toBuilder = useCallback(() => setTab("builder"), []);
  const saveFromTab = useCallback((which) => {
    setTab("builder");
    setModal(which);
  }, []);
  const [validation, setValidation] = useState(null);
  const [validating, setValidating] = useState(false);
  const [checkedSig, setCheckedSig] = useState(null);
  const idRef = useRef(1);
  const wrapper = useRef(null);
  // The diagram the route last loaded (an id, or the imported graph): loaded
  // once each. A save sets it to the saved id, so the route catching up with
  // the save doesn't load the diagram again.
  const loadedRef = useRef(null);
  // Full screen (the toolbar and canvas cover the screen). One Builder either
  // way: only its container's classes change, so nothing on the canvas resets.
  const builderRef = useRef(null);
  const fullBtnRef = useRef(null); // the button on show: on the canvas, or Exit in the toolbar
  const moreBtnRef = useRef(null); // ⋯: where Full screen sits when the toolbar is narrow
  // Focus returns to the toolbar's Full screen button, or to ⋯ when that has moved into it.
  const [fullFocusRef] = useState(() => ({
    get current() {
      const b = fullBtnRef.current;
      return b && b.getClientRects().length ? b : moreBtnRef.current;
    },
  }));
  const { full, toggle: toggleFull, exit: exitFull } = useFullScreen(builderRef, { returnFocus: fullFocusRef });
  // Saved or not, for the full-screen status (the page's title is hidden there):
  // the diagram as last opened or saved, against the canvas now.
  const [savedSnap, setSavedSnap] = useState(null);
  const rebaseRef = useRef(true);
  // Always-current snapshot of the canvas, so the AI assistant can read the
  // live diagram via the bridge without stale-closure issues.
  const liveRef = useRef({ nodes: [], edges: [], unit: "" });
  // A block named in the check as needing a life model: open its model on the Builder.
  const openBlockModel = useCallback((id) => {
    const nodes = liveRef.current?.nodes || [];
    const node = nodes.find((x) => x.id === id);
    if (!node) return;
    setTab("builder");
    if (node.type === "standby") {
      setStandbyCtx({ nodeId: id, ...node.data });
      setModal("standby");
      return;
    }
    setModalNodeId(originalId(nodes, id));
    setModal("lifemodel");
  }, []);
  liveRef.current = { nodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField };
  const { screenToFlowPosition, fitView, getNodes, getEdges, deleteElements } = useReactFlow();
  // The builder's own width (NARROW_BUILDER): measured, as the pane beside the tree is narrower
  // than the screen (and full screen wider than the page). 0 while another tab shows.
  const shellRef = useRef(null);
  const [builderW, setBuilderW] = useState(0);
  useLayoutEffect(() => {
    const el = builderRef.current;
    if (!el) return undefined;
    setBuilderW(el.clientWidth);
    if (typeof ResizeObserver === "undefined") return undefined;
    const ro = new ResizeObserver(() => setBuilderW(el.clientWidth));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  // A key for the builder: on the page, anywhere; in the Explorer, only from inside the builder
  // (or with nothing focused, after a click on the canvas), so the tree's keys stay the tree's.
  const ownsKey = useCallback((e) => {
    // A key pressed in the Phased mission pane is the pane's, never the canvas's (C, F2, Delete, undo).
    if (e.target?.closest?.(".rbd-phases-pane")) return false;
    if (!embedded) return true;
    const t = e.target;
    return !t || t === document.body || t === document.documentElement || !!shellRef.current?.contains(t);
  }, [embedded]);
  // Fit once React Flow has measured the nodes just set (#309). A saved
  // diagram reopened with blocks off-screen: its load ran in a callback from
  // the first render, whose fitView was React Flow's no-op stand-in (the
  // viewport wasn't ready), and fitting in the next frame came before the
  // nodes had sizes. So: the current fitView, once every one of ``expected``
  // is in the flow with a size (a second at most).
  const fitViewRef = useRef(fitView);
  fitViewRef.current = fitView;
  // The canvas runs down to the bottom of the frame (never under CANVAS_MIN),
  // so a wide, flat diagram doesn't leave the page empty below the card; the
  // fit then centres it. A phone, or a diagram with next to nothing on it
  // (room to build), keeps the whole frame. Returns whether the canvas could
  // be measured (not while its tab is hidden).
  const [canvasH, setCanvasH] = useState(null);
  const sizedRef = useRef(false);
  const sizeCanvas = useCallback(() => {
    const el = wrapper.current;
    const W = el?.clientWidth || 0;
    if (!W) return false;
    const placed = getNodes().filter((n) => n.width && n.height);
    // In the Explorer's table area the canvas fills the pane (CSS), whatever the diagram.
    if (embedded || W < 640 || placed.length <= 3) {
      setCanvasH(null);
      return true;
    }
    const room = window.innerHeight - el.getBoundingClientRect().top - FRAME_BOTTOM;
    setCanvasH(Math.round(Math.max(CANVAS_MIN, room)));
    return true;
  }, [getNodes, embedded]);
  const fitWhenMeasured = useCallback((expected) => {
    const ids = (expected || []).map((n) => n.id);
    let frames = 0;
    const attempt = () => {
      const byId = new Map(getNodes().map((n) => [n.id, n]));
      const ready = ids.every((id) => byId.get(id)?.width && byId.get(id)?.height);
      if ((ready && frames > 0) || frames > 60) {
        sizedRef.current = sizeCanvas();
        // Fit once React Flow has seen the canvas's new height.
        window.requestAnimationFrame(() => window.requestAnimationFrame(
          () => fitViewRef.current(fitOptionsFor(wrapper.current?.clientWidth, embedded))));
      } else {
        frames += 1;
        window.requestAnimationFrame(attempt);
      }
    };
    window.requestAnimationFrame(attempt);
  }, [getNodes, sizeCanvas, embedded]);
  // Opening or closing the Phased mission pane narrows or widens the canvas: fit the diagram to it
  // again, so every block stays in view while its phases are picked.
  const phasesFitRef = useRef(phasesOpen);
  useEffect(() => {
    if (phasesFitRef.current === phasesOpen) return;
    phasesFitRef.current = phasesOpen;
    if (!phone && tab === "builder") fitWhenMeasured();
  }, [phasesOpen, phone, tab, fitWhenMeasured]);
  // A diagram loaded while another tab showed is sized when the canvas is.
  useEffect(() => {
    if (tab === "builder" && !sizedRef.current) fitWhenMeasured();
  }, [tab, fitWhenMeasured]);
  // In a pane beside the tree the canvas changes size after the diagram is first fitted (the tree
  // takes its width once its rows are read), which left the diagram fitted to a canvas that was
  // no longer there: part of it off one side. So there it is fitted again whenever the canvas
  // changes size, until the reader moves the view themselves.
  const movedRef = useRef(false);
  useEffect(() => {
    const el = wrapper.current;
    if (!embedded || !el || typeof ResizeObserver === "undefined") return undefined;
    let w = el.clientWidth;
    let h = el.clientHeight;
    let timer = 0;
    const ro = new ResizeObserver(() => {
      if (el.clientWidth === w && el.clientHeight === h) return;
      w = el.clientWidth;
      h = el.clientHeight;
      if (movedRef.current || !w || !h) return;
      window.clearTimeout(timer);
      timer = window.setTimeout(() => fitViewRef.current({ ...fitOptionsFor(w, true), duration: 0 }), 60);
    });
    ro.observe(el);
    return () => {
      ro.disconnect();
      window.clearTimeout(timer);
    };
  }, [embedded]);
  const nodeTypes = useMemo(
    () => ({
      component: ComponentNode,
      knode: KNode,
      standby: StructureNode,
      loadshare: StructureNode,
      series: StructureNode,
      parallel: StructureNode,
      subsystem: StructureNode,
    }),
    []
  );
  const newId = useCallback(
    (type) => `${TYPE_PREFIX[type] || "n"}${idRef.current++}`,
    []
  );

  // A diagram linked to a position (built from it, or a New blank RBD there): each block standing
  // for a position takes its planned work from that position's tasks (rbdTreePlan.js), read now
  // and again when the blocks change or the window comes back into view. Nothing is copied into
  // the diagram: calculations use calcNodes, saving uses nodes.
  const maintenanceOn = !!useRoles()?.has?.maintenance;
  const [treePlan, setTreePlan] = useState(null);
  const [treeTick, setTreeTick] = useState(0);
  const blocksKey = useMemo(() => treeKey(nodes, rbdUnit), [nodes, rbdUnit]);
  useEffect(() => {
    if (!maintenanceOn || !savedRbdId) {
      setTreePlan(null);
      return undefined;
    }
    let live = true;
    const t = setTimeout(() => {
      getRbdTreePlan(savedRbdId, treeGraph(liveRef.current.nodes, liveRef.current.unit))
        .then((d) => live && setTreePlan(d?.position ? d : null))
        .catch(() => live && setTreePlan(null));
    }, 300);
    return () => { live = false; clearTimeout(t); };
  }, [maintenanceOn, savedRbdId, blocksKey, treeTick]);
  useEffect(() => {
    if (!maintenanceOn || !savedRbdId) return undefined;
    const again = () => { if (document.visibilityState !== "hidden") setTreeTick((n) => n + 1); };
    window.addEventListener("focus", again);
    document.addEventListener("visibilitychange", again);
    return () => { window.removeEventListener("focus", again); document.removeEventListener("visibilitychange", again); };
  }, [maintenanceOn, savedRbdId]);
  const calcNodes = useMemo(() => (repairable ? applyTreePlan(nodes, treePlan) : nodes), [nodes, treePlan, repairable]);

  // Validate the current diagram against the backend (RePyability). A
  // position-independent signature lets us flag the result as stale once the
  // diagram changes.
  const sig = useMemo(
    () => graphSignature({ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }),
    [calcNodes, edges, rbdUnit, repairable, ccfGroups, costsField]
  );
  const validationStale = validation != null && sig !== checkedSig;
  const saveGraph = useMemo(
    () => ({ nodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }),
    [nodes, edges, rbdUnit, repairable, ccfGroups, costsField]
  );
  // The diagram as it is now, as a string to compare (what a save keeps).
  const snapNow = useMemo(() => rbdSaveSnapshot(saveGraph), [saveGraph]);
  const saveGraphRef = useRef(saveGraph);
  saveGraphRef.current = saveGraph;
  // Undo and Redo (rbdHistory.js): every edit on this canvas, for this session. Autosave keeps
  // each change, so this is the way back from one. Started again when a diagram is opened.
  const [history, setHistory] = useState(emptyHistory);
  const historyRef = useRef(history);
  historyRef.current = history;
  const putHistory = useCallback((h) => { historyRef.current = h; setHistory(h); }, []);
  // A diagram opened with a change already made to it (a model's "Add to an RBD"): it counts as
  // changed, so autosave keeps the change.
  const changedOnOpenRef = useRef(false);
  useEffect(() => {
    if (!rebaseRef.current) return;
    rebaseRef.current = false;
    setSavedSnap(changedOnOpenRef.current ? "" : snapNow);
    changedOnOpenRef.current = false;
    putHistory(resetHistory(saveGraph, snapNow));
  }, [saveGraph, snapNow, putHistory]);
  // Not changed while a diagram just loaded waits for its snapshot (the effect above).
  const rebasing = rebaseRef.current;
  // Changed since it was opened or saved.
  const dirty = !rebasing && savedSnap != null && snapNow !== savedSnap;
  // Each change is a step for Undo; a drag is one step (where it's let go), not one per frame.
  const dragging = nodes.some((n) => n.dragging);
  useEffect(() => {
    if (rebasing || dragging) return;
    putHistory(recordHistory(historyRef.current, saveGraphRef.current, snapNow));
  }, [snapNow, rebasing, dragging, putHistory]);
  // An edit made in the moment before it counts as a step can be undone too.
  const dirtySinceStep = !rebasing && history.present != null && snapNow !== history.present.key;
  // An unsaved diagram's canvas, for the page to keep over a reload (views/RbdBuilder.jsx).
  useEffect(() => {
    // Only once it differs from what was opened: an untouched starter isn't "your edits".
    if (onDraft && !savedRbdId && rbdDirty({ rebasing, graph: saveGraph, savedSnap })) onDraft(saveGraph);
  }, [onDraft, savedRbdId, saveGraph, rebasing, savedSnap]);

  // Validation: one check at a time, the latest wins (an answer for an older diagram that comes
  // back late is dropped).
  const checkSeq = useRef(0);
  const runValidate = useCallback(async () => {
    checkSeq.current += 1;
    const mine = checkSeq.current;
    setValidating(true);
    try {
      const v = await validateRbd({ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField });
      if (mine !== checkSeq.current) return v;
      setValidation(v);
      setCheckedSig(graphSignature({ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }));
      return v;
    } catch (err) {
      if (mine !== checkSeq.current) return null;
      const v = {
        valid: false,
        analytic: false,
        can_calculate: false,
        errors: [err.message],
        warnings: [],
        non_analytic_nodes: {},
      };
      setValidation(v);
      setCheckedSig(graphSignature({ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }));
      return v;
    } finally {
      if (mine === checkSeq.current) setValidating(false);
    }
  }, [calcNodes, edges, rbdUnit, repairable, ccfGroups, costsField]);
  // The check runs by itself a moment after each change (there's no Validate button).
  const runValidateRef = useRef(runValidate);
  runValidateRef.current = runValidate;
  useEffect(() => {
    if (rebasing || (validation != null && sig === checkedSig)) return undefined;
    const t = setTimeout(() => runValidateRef.current(), 800);
    return () => clearTimeout(t);
  }, [sig, checkedSig, rebasing]); // eslint-disable-line react-hooks/exhaustive-deps

  const onConnect = useCallback(
    (params) => setEdges((eds) => addEdge({ ...params, ...EDGE_OPTIONS }, eds)),
    [setEdges]
  );
  // Connect to › on a block's menu: one line from it to the block picked.
  const connectTo = useCallback((source, target) => {
    onConnect({ source, target, sourceHandle: null, targetHandle: null });
    const name = (nid) => blockName(nodes.find((n) => n.id === nid) || { id: nid });
    setConnectHint(`Connected ${name(source)} to ${name(target)}.`);
  }, [onConnect, nodes]);

  // Wire up the selected blocks without dragging between handles (press C).
  //
  // An RBD is stages in series, each holding components in parallel — so the
  // selection is grouped into columns by x and consecutive columns are joined
  // every-to-every. Two blocks side by side become one link; one block plus two
  // stacked ones becomes a fan-out into a redundant stage; box-select a region
  // and it wires the whole thing up in one press. addEdge skips connections that
  // already exist, so pressing it twice is harmless.
  // Clicked one at a time (#299), the blocks are wired in the order clicked:
  // a series chain, whatever their positions on screen.
  const clickOrder = useRef({ ids: [], ordered: true });
  const onSelectionChange = useCallback(({ nodes: selected }) => {
    clickOrder.current = trackSelection(clickOrder.current, (selected || []).map((n) => n.id));
  }, []);
  const connectSelected = useCallback(() => {
    const chosen = nodes.filter((n) => n.selected);
    if (chosen.length < 2) {
      setConnectHint("Click two or more blocks in order (shift-click), then press C.");
      return;
    }
    const order = clickOrder.current;
    const chosenIds = new Set(chosen.map((n) => n.id));
    if (order.ordered && order.ids.length === chosen.length && order.ids.every((id) => chosenIds.has(id))) {
      let added = 0;
      setEdges((eds) => {
        const next = chainPairs(order.ids).reduce(
          (acc, [source, target]) => addEdge({ source, target, ...EDGE_OPTIONS }, acc),
          eds
        );
        added = next.length - eds.length;
        return next;
      });
      setConnectHint(
        added
          ? `Connected ${added} link${added === 1 ? "" : "s"} in the order you clicked.`
          : "Those blocks are already connected."
      );
      return;
    }
    const columns = [];
    for (const n of [...chosen].sort((a, b) => (a.position?.x ?? 0) - (b.position?.x ?? 0))) {
      const last = columns[columns.length - 1];
      // Same column if within half a column gap of the one being built.
      if (last && Math.abs((n.position?.x ?? 0) - last.x) < COL_GAP / 2) last.items.push(n);
      else columns.push({ x: n.position?.x ?? 0, items: [n] });
    }
    if (columns.length < 2) {
      setConnectHint("Those blocks are stacked in one column — nothing to connect in series.");
      return;
    }
    const pairs = [];
    for (let i = 0; i < columns.length - 1; i += 1)
      for (const s of columns[i].items)
        for (const t of columns[i + 1].items) pairs.push([s.id, t.id]);

    let added = 0;
    setEdges((eds) => {
      const next = pairs.reduce(
        (acc, [source, target]) => addEdge({ source, target, ...EDGE_OPTIONS }, acc),
        eds
      );
      added = next.length - eds.length;
      return next;
    });
    setConnectHint(
      added
        ? `Connected ${added} link${added === 1 ? "" : "s"}.`
        : "Those blocks are already connected."
    );
  }, [nodes, setEdges]);

  // C connects the selection. Ignored while typing, while a menu or modal is
  // open, and whenever a modifier is down so Cmd/Ctrl+C still copies.
  useEffect(() => {
    if (tab !== "builder" || modal || menu) return undefined;
    const onKey = (e) => {
      if (e.key !== "c" && e.key !== "C") return;
      if (e.metaKey || e.ctrlKey || e.altKey || !ownsKey(e)) return;
      const el = e.target;
      if (el?.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el?.tagName) || el?.closest?.(".sel-trigger, .sel-menu")) return;
      e.preventDefault();
      connectSelected();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [tab, modal, menu, connectSelected, ownsKey]);

  // Full screen is the Builder's: another tab (the results) shows on the page.
  useEffect(() => {
    if (tab !== "builder") exitFull();
  }, [tab, exitFull]);
  // Entering or leaving full screen fits the diagram to the new size (and,
  // back on the page, sizes the canvas to it again).
  const fullSeen = useRef(full);
  useEffect(() => {
    if (fullSeen.current === full) return;
    fullSeen.current = full;
    fitWhenMeasured();
  }, [full, fitWhenMeasured]);

  // Wires removed below what a vote node needs: it's clamped to the inputs left, and the
  // flash says so (never silently). Wiring in never changes it.
  const onEdgesChangeVotes = useCallback((changes) => {
    const removed = new Set(changes.filter((c) => c.type === "remove").map((c) => c.id));
    if (removed.size) {
      const all = getEdges();
      const { nodes: next, clamped } = clampVotes(getNodes(), inputCounts(all),
        inputCounts(all.filter((e) => !removed.has(e.id))));
      if (clamped.length) {
        const ids = new Set(clamped.map((c) => c.id));
        setNodes((nds) => nds.map((nd) => (ids.has(nd.id) ? next.find((x) => x.id === nd.id) : nd)));
        setConnectHint(clampNote(clamped));
      }
    }
    onEdgesChange(changes);
  }, [getEdges, getNodes, setNodes, onEdgesChange]);
  // "Make it a Repeat block": a like block on a parallel path becomes the same unit as the first.
  const makeRepeatOf = useCallback((origId, copyId) => {
    setNodes((nds) => turnIntoRepeat(nds, origId, copyId));
    const name = (id) => nodes.find((x) => x.id === id)?.data?.label || "the block";
    setConnectHint(`${name(copyId)} is now ↺ ${name(origId)}: one unit, drawn in both places.`);
  }, [setNodes, nodes]);
  // "They're separate units": the like pair is two real units; the check stops asking.
  const keepSeparate = useCallback((origId, copyId) => {
    setNodes((nds) => markSeparate(nds, origId, copyId));
    const name = (id) => nodes.find((x) => x.id === id)?.data?.label || "the block";
    setConnectHint(`${name(copyId)} and ${name(origId)} stay two units.`);
  }, [setNodes, nodes]);
  // "Both needed": like blocks in series really are all needed; the check stops asking (SUP-AVL-02).
  const keepAllNeeded = useCallback((ids) => {
    setNodes((nds) => markAllNeeded(nds, ids));
    const names = ids.map((id) => nodes.find((x) => x.id === id)?.data?.label || "the block");
    setConnectHint(`${names.join(" and ")} stay in series, each needed.`);
  }, [setNodes, nodes]);
  // "Make it 1 of 2" on a vote node that needs all of its inputs.
  const fixVote = useCallback((id, n) => {
    setNodes((nds) => nds.map((nd) => (nd.id === id ? { ...nd, data: { ...nd.data, n } } : nd)));
  }, [setNodes]);

  // "Download as Python": the saved diagram as a standalone SurPyval +
  // RePyability script. Free for every viewer (samples and shared diagrams
  // too). Also triggered by a `reliafy:rbd-export` window event, e.g. from the
  // availability upgrade card.
  // "Download as RePyability JSON" (#174) sits beside it: the same diagram as
  // RePyability's to_json document, which Reliafy's Import also reads back.
  const [exporting, setExporting] = useState(null); // "python" | "json" while downloading
  const exportingRef = useRef(false);
  const evaluateAtRef = useRef(null); // the Calculator's "Evaluate at t"
  useEffect(() => {
    const onAt = (e) => { evaluateAtRef.current = e.detail ?? null; };
    window.addEventListener(RBD_EVALUATE_AT_EVENT, onAt);
    return () => window.removeEventListener(RBD_EVALUATE_AT_EVENT, onAt);
  }, []);
  const exportAs = useCallback(async (kind) => {
    const python = kind === "python";
    if (!savedRbdId) {
      setConnectHint(`Save the diagram first to download it as ${python ? "Python" : "RePyability JSON"}.`);
      return;
    }
    if (exportingRef.current) return;
    exportingRef.current = true;
    setExporting(kind);
    try {
      const file = await (python ? downloadRbdPython(savedRbdId, evaluateAtRef.current) : downloadRbdJson(savedRbdId));
      setConnectHint(`Downloaded ${file} (the last saved version).`);
    } catch (e) {
      setConnectHint(e.message || `Couldn't download the ${python ? "script" : "file"}.`);
    } finally {
      exportingRef.current = false;
      setExporting(null);
    }
  }, [savedRbdId]);
  const exportPython = useCallback(() => exportAs("python"), [exportAs]);

  useEffect(() => {
    const onExport = () => exportPython();
    window.addEventListener("reliafy:rbd-export", onExport);
    return () => window.removeEventListener("reliafy:rbd-export", onExport);
  }, [exportPython]);

  const autoLayout = useCallback(() => {
    setNodes((nds) => autoLayoutNodes(nds, edges));
    // Recenter/zoom once the new positions have been applied.
    fitWhenMeasured();
  }, [setNodes, edges, fitWhenMeasured]);

  // Manually mark a node working/failed, or clear it (state = null).
  const setNodeState = useCallback(
    (id, state) => {
      setNodes((nds) => {
        const target = originalId(nds, id); // a repeated block pins its original
        return nds.map((node) =>
          node.id === target ? { ...node, data: { ...node.data, state } } : node
        );
      });
    },
    [setNodes]
  );

  // A new block in a diagram whose every block is repaired instantly is too
  // (#299: set once for the whole diagram).
  const addComponent = useCallback(
    (flowPos) => {
      const n = idRef.current++;
      const id = `c${n}`;
      setNodes((nds) =>
        nds.concat({
          id,
          type: "component",
          data: {
            label: `Component ${n}`, model: null,
            ...(repairable && allInstant(nds) ? { instant_repair: true } : {}),
          },
          position: clearSpot(nds, flowPos || { x: 240, y: 40 + ((n * 70) % 200) }),
          ...HORIZONTAL,
        })
      );
    },
    [setNodes, repairable]
  );

  // A new voting node or junction (n = 1), not yet placed.
  const makeKNode = useCallback(
    (n, k, label = null) => ({
      id: `k${idRef.current++}`,
      type: "knode",
      data: { n, ...(k != null ? { k } : {}), ...(label ? { label } : {}) },
      position: { x: 0, y: 0 },
    }),
    []
  );

  // A new structural block (standby / load-sharing / series / parallel / sub-system), not yet placed.
  const makeBlock = useCallback(
    (kind) => {
      const id = newId(kind);
      const data = { kind, label: BLOCK_TYPES[kind].label };
      if (BLOCK_TYPES[kind].count) {
        data.n = 2;
        data.model = null;
      } else if (kind === "standby") {
        Object.assign(data, {
          model: null,
          spares: 1,
          // Cold: a duty unit with a spare that starts when it's switched in,
          // the usual standby (a hot one is plain active redundancy). The
          // chance it starts shows on the block and in its dialog.
          cold: true,
          dormancy: 0,
          startProb: 1,
          standbyModel: null,
        });
      } else if (kind === "loadshare") {
        Object.assign(data, { model: null, load: "", units: 2, k: 1 });
      } else if (kind === "subsystem") {
        data.rbd = null;
      }
      return { id, type: kind, data, position: { x: 0, y: 0 }, ...HORIZONTAL };
    },
    [newId]
  );

  // A block dropped where asked (the canvas's right-click menu: at the
  // pointer), unwired, clear of the blocks already there (a vote or a standby
  // group dropped on a neighbour hid it).
  const dropBlock = useCallback(
    (block, flowPos) => {
      setNodes((nds) =>
        nds.concat({ ...block, position: clearSpot(nds, flowPos || { x: 240, y: 40 + ((idRef.current * 70) % 200) }) })
      );
    },
    [setNodes]
  );
  const addKNode = useCallback(
    (flowPos, n, k, label = null) => dropBlock(makeKNode(n, k, label), flowPos),
    [dropBlock, makeKNode]
  );
  const addBlock = useCallback((kind, flowPos) => dropBlock(makeBlock(kind), flowPos), [dropBlock, makeBlock]);

  // Duplicate a node (offset, deselected, deep-copied data).
  const cloneNode = useCallback(
    (id) => {
      setNodes((nds) => {
        const node = nds.find((n) => n.id === id);
        if (!node) return nds;
        // Below the original, clear of every block (a copy dropped on top of it looked like nothing happened).
        return nds.concat({
          ...node,
          id: newId(node.type),
          position: clearSpot(nds, { x: node.position.x, y: node.position.y + STEP_Y }),
          selected: false,
          data: JSON.parse(JSON.stringify(node.data)),
        });
      });
    },
    [setNodes, newId]
  );

  // Repeated block (#102): a linked copy of a component, drawn again elsewhere
  // (e.g. one power supply feeding two trains) and analysed as the same one.
  const repeatNode = useCallback(
    (id) => {
      const copyId = newId("component");
      setNodes((nds) => {
        const copy = makeRepeat(nds, id, copyId);
        return copy ? nds.concat(copy) : nds;
      });
    },
    [setNodes, newId]
  );

  // Removing a component hands its model to its first copy (see
  // promoteRepeats) — whether it's deleted from the menu or with the keyboard.
  const handleNodesChange = useCallback(
    (changes) => {
      const removed = changes.filter((c) => c.type === "remove").map((c) => c.id);
      if (removed.length) {
        setNodes((nds) => promoteRepeats(nds, removed));
        // A series block deleted with the keyboard leaves its line joined up.
        const bridges = bridgeEdges(getEdges(), removed);
        if (bridges.length) setEdges((eds) => [...eds, ...bridges]);
      }
      onNodesChange(changes);
    },
    [setNodes, setEdges, getEdges, onNodesChange]
  );

  // Apply the n/k from the modal: add a new node or update the edited one.
  const placeNewRef = useRef(null);
  const submitKnode = useCallback(
    ({ n, k, label }) => {
      if (knodeCtx?.mode === "edit") {
        setNodes((nds) =>
          nds.map((node) => {
            if (node.id !== knodeCtx.nodeId) return node;
            const { label: _old, ...rest } = node.data;
            return { ...node, data: { ...rest, n, ...(k != null ? { k } : {}), ...(label ? { label } : {}) } };
          })
        );
      } else if (knodeCtx?.wire) {
        placeNewRef.current?.(makeKNode(n, k, label), label || "a voting node");
      } else {
        addKNode(knodeCtx?.flowPos, n, k, label);
      }
      setModal(null);
      setKnodeCtx(null);
    },
    [knodeCtx, setNodes, addKNode, makeKNode]
  );

  // Set the count n on a series/parallel block; or, for a new one, add it with that n:
  // where the right-click was, or wired in place as + Add block places any block.
  const submitCount = useCallback(
    ({ n }) => {
      if (countCtx?.mode === "add") {
        const block = makeBlock(countCtx.kind);
        block.data.n = n;
        if (countCtx.flow) dropBlock(block, countCtx.flow);
        else placeNewRef.current?.(block, `a ${countCtx.kind} block of ${n}`);
        setModal(null);
        setCountCtx(null);
        return;
      }
      setNodes((nds) =>
        nds.map((node) =>
          node.id === countCtx?.nodeId
            ? { ...node, data: { ...node.data, n } }
            : node
        )
      );
      setModal(null);
      setCountCtx(null);
    },
    [countCtx, setNodes, makeBlock, dropBlock]
  );
  // Ask for n before a Series / Parallel (n identical) block goes in: 2 to start with.
  const askCount = useCallback((kind, flow = null) => {
    setCountCtx({ mode: "add", kind, flow, n: 2, label: BLOCK_TYPES[kind]?.label });
    setModal("count");
  }, []);

  // Apply the standby configuration to the targeted standby node.
  const submitStandby = useCallback(
    (config) => {
      setNodes((nds) =>
        nds.map((node) =>
          node.id === standbyCtx?.nodeId
            ? {
                ...node,
                // A repairable group's costs, priority and own repairer (#156):
                // a null removes the key, as for a component's extras.
                data: applyBlockExtras({ ...node.data, ...config }, {
                  costs: config.costs, crew_priority: config.crew_priority,
                  repair_one_at_a_time: config.repair_one_at_a_time, capacity: config.capacity,
                }),
              }
            : node
        )
      );
      setModal(null);
      setStandbyCtx(null);
    },
    [standbyCtx, setNodes]
  );

  // Apply the load-sharing configuration to the targeted node.
  const submitLoadshare = useCallback(
    (config) => {
      setNodes((nds) =>
        nds.map((node) =>
          node.id === loadshareCtx?.nodeId
            ? { ...node, data: { ...node.data, ...config } }
            : node
        )
      );
      setModal(null);
      setLoadshareCtx(null);
    },
    [loadshareCtx, setNodes]
  );

  // Assign a saved RBD to the targeted sub-system node.
  const pickSubsystem = useCallback(
    (rbd) => {
      setNodes((nds) =>
        nds.map((node) =>
          node.id === subsystemNodeId
            ? { ...node, data: { ...node.data, rbd } }
            : node
        )
      );
      setModal(null);
      setSubsystemNodeId(null);
    },
    [subsystemNodeId, setNodes]
  );

  // Persist the current diagram as a saved RBD (updates the open one if any).
  // ``asNew`` (Save as new) saves a copy under a new id and opens it.
  // ``auto``: autosave's, which leaves any open dialog alone and isn't a new id for the page.
  // The last saved time is kept in a ref too, so one save straight after another sends the
  // newer one (else the server would call it a conflict).
  const updatedAtRef = useRef(null);
  updatedAtRef.current = savedRbdUpdatedAt;
  // The Calculator's last calculation at a typed time ({ rbdId, evaluate_at, band }): sent with the
  // next save of that diagram (or of the unsaved one it was made on), which keeps it as the time its
  // shared page and report sections read it at.
  const lastCalcRef = useRef(null);
  useEffect(() => {
    const onCalc = (e) => { lastCalcRef.current = e.detail || null; };
    window.addEventListener(RBD_CALCULATED_EVENT, onCalc);
    return () => window.removeEventListener(RBD_CALCULATED_EVENT, onCalc);
  }, []);
  const calcFor = (id) => {
    const c = lastCalcRef.current;
    return c && (c.rbdId == null || c.rbdId === id) ? { evaluate_at: c.evaluate_at, band: c.band ?? null } : null;
  };
  const onSaveRbd = useCallback(
    async (name, asNew = false, { auto = false } = {}) => {
      const graph = saveGraphRef.current;
      const saved = await saveRbd(name, graph, asNew ? null : savedRbdId, asNew ? null : updatedAtRef.current,
        { auto, calc: calcFor(savedRbdId) });
      loadedRef.current = saved.id;
      updatedAtRef.current = saved.updated_at || null;
      setSavedSnap(rbdSaveSnapshot(graph));
      setSavedRbdId(saved.id);
      setSavedRbdName(name);
      setSavedRbdUpdatedAt(saved.updated_at || null);
      setSavedRbdReadOnly(false);
      if (!auto) setModal(null);
      if (!auto) setAutosaveHeld(false);
      onSaved?.(saved.id, { auto });
    },
    [savedRbdId, onSaved]
  );

  // Rename… in the page's ⋯ menu (DES-J10): the name alone, as the RBDs list's Rename… does; the
  // new saved time is kept so the next save isn't taken for a conflict.
  const renameSaved = useCallback(async (name) => {
    if (!savedRbdId) return;
    const saved = await renameRbd(savedRbdId, name);
    updatedAtRef.current = saved.updated_at || updatedAtRef.current;
    setSavedRbdUpdatedAt(updatedAtRef.current);
    setSavedRbdName(saved.name || name);
  }, [savedRbdId]);
  // The page header shows the diagram's name and holds Rename…, Share and Copy ID.
  useEffect(() => {
    onMeta?.({ id: savedRbdId, name: savedRbdName, readOnly: savedRbdReadOnly, rename: renameSaved });
  }, [onMeta, savedRbdId, savedRbdName, savedRbdReadOnly, renameSaved]);

  // Save (#303): a diagram the user has named and can write saves straight
  // away; an unsaved one, or a shared sample (saved as a copy), asks for a
  // name. A failed save opens the dialog with the reason.
  const [saveError, setSaveError] = useState(null);
  const quickSave = useCallback(async () => {
    setSaveError(null);
    if (!savedRbdId || savedRbdReadOnly || !savedRbdName.trim()) {
      setTab("builder");
      setModal("saverbd");
      return;
    }
    try {
      await onSaveRbd(savedRbdName);
      setConnectHint("Saved.");
    } catch (e) {
      setSaveError(e);
      setTab("builder");
      setModal("saverbd");
    }
  }, [savedRbdId, savedRbdReadOnly, savedRbdName, onSaveRbd]);

  // Autosave (rbdAutosave.js): a diagram the user can write, once it has a name, saves itself a
  // moment after each change, unless they turned autosave off (Settings, or ⋯ here). A sample,
  // a shared diagram or one not saved yet keeps the explicit Save. Invalid half-built diagrams
  // save too: the check says what's wrong, it never stops a save.
  const { autosave: autosavePref } = useEditorPrefs();
  // A design applied from the Design tab holds autosave until the user saves (autosaveActive).
  const [autosaveHeld, setAutosaveHeld] = useState(false);
  const autosave = autosaveActive({ pref: autosavePref, savedId: savedRbdId, readOnly: savedRbdReadOnly,
    name: savedRbdName, held: autosaveHeld });
  // Back to the saved diagram (Undo): nothing to hold.
  useEffect(() => { if (!dirty) setAutosaveHeld(false); }, [dirty]);
  const [saveState, setSaveState] = useState({ state: "idle", error: null });
  const autoSaveRef = useRef(null);
  autoSaveRef.current = () => onSaveRbd(savedRbdName, false, { auto: true });
  const saverRef = useRef(null);
  if (!saverRef.current) {
    saverRef.current = createAutosaver({ save: () => autoSaveRef.current(), onState: setSaveState });
  }
  useEffect(() => {
    const saver = saverRef.current;
    if (!autosave) saver.cancel();
    else if (dirty) saver.schedule();
  }, [autosave, dirty, snapNow]);
  // Closing the builder (the pane, or another page) with a save waiting: save it now.
  useEffect(() => () => {
    const saver = saverRef.current;
    saver.flush();
    saver.dispose();
  }, []);
  const saveStatus = useMemo(
    () => rbdSaveStatus({ savedId: savedRbdId, readOnly: savedRbdReadOnly, dirty, autosave, saveState: saveState.state,
      error: saveState.error, held: autosaveHeld }),
    [savedRbdId, savedRbdReadOnly, dirty, autosave, saveState, autosaveHeld]
  );
  // Leaving would lose changes (autosave off, or its save failed): the Explorer's pane asks
  // before closing, and the page asks before a link takes it away.
  const losesChanges = leaveLosesChanges({ dirty, autosave, saveState: saveState.state });
  useEffect(() => { onDirty?.(losesChanges); }, [onDirty, losesChanges]);
  // Also the update bar's unsaved signal: a new release doesn't reload the tab over changes
  // or a save still going.
  useUnsavedSignal("rbd-editor", losesChanges || savePending({ dirty, autosave, saveState: saveState.state }));
  // Closing or reloading the tab: with autosave on, a waiting save goes out at once (keepalive,
  // so it finishes as the page goes) and nothing is asked. The browser asks only when changes
  // would be lost (autosave off, its save failed, or the diagram is too big to send that way).
  const unloadRef = useRef(null);
  unloadRef.current = () => {
    const state = { dirty, autosave, saveState: saveState.state };
    const graph = saveGraphRef.current;
    const bodyBytes = state.dirty || savePending(state) ? JSON.stringify(graph || {}).length : 0;
    const act = unloadAction({ ...state, bodyBytes });
    if (act === "send") {
      saveRbd(savedRbdName, graph, savedRbdId, updatedAtRef.current,
        { auto: true, keepalive: true, calc: calcFor(savedRbdId) }).catch(() => {});
    }
    return act === "ask";
  };
  const watchUnload = losesChanges || savePending({ dirty, autosave, saveState: saveState.state });
  useEffect(() => {
    if (!watchUnload) return undefined;
    const onUnload = (e) => {
      if (unloadRef.current()) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", onUnload);
    return () => window.removeEventListener("beforeunload", onUnload);
  }, [watchUnload]);
  const confirm = useConfirm();
  const navigate = useNavigate();
  useEffect(() => {
    // In the Explorer the pane asks itself (onDirty).
    if (embedded || !watchUnload) return undefined;
    const leave = (url) => navigate(url.pathname + url.search + url.hash);
    const onClick = (e) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const a = e.target?.closest?.("a[href]");
      if (!a || (a.target && a.target !== "_self") || a.hasAttribute("download")) return;
      const url = new URL(a.href, window.location.href);
      if (url.origin !== window.location.origin || url.pathname === window.location.pathname) return;
      e.preventDefault();
      e.stopPropagation();
      const ask = () => confirm({
        title: "Leave without saving?",
        body: "Your changes to this diagram aren't saved. Leave and lose them, or stay and Save.",
        confirmLabel: "Leave without saving",
        cancelLabel: "Stay",
      }).then((ok) => { if (ok) leave(url); });
      // Autosave on: save what waits first, then go; ask only if that save fails.
      if (losesChanges) { ask(); return; }
      const saver = saverRef.current;
      saver.flush().then(() => (saver.state === "failed" ? ask() : leave(url)));
    };
    document.addEventListener("click", onClick, true);
    return () => document.removeEventListener("click", onClick, true);
  }, [embedded, watchUnload, losesChanges, confirm, navigate]);
  const toggleAutosave = useCallback(() => {
    saveEditorPrefs({ autosave: !autosavePref }).catch(() => setConnectHint("Couldn't change autosave. Try again in a moment."));
  }, [autosavePref]);

  // Replace the canvas with a saved graph; bump the id counter past loaded ids.
  const loadGraph = useCallback(
    (graph, id, name, updatedAt = null, readOnly = false) => {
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
      setSavedRbdId(id);
      setSavedRbdName(name);
      setSavedRbdUpdatedAt(updatedAt);
      setSavedRbdReadOnly(readOnly);
      rebaseRef.current = true;
      fitWhenMeasured(loadedNodes);
    },
    [setNodes, setEdges, fitWhenMeasured]
  );

  // ``model`` (a model's "Add to an RBD", #294): opened with its block added.
  const openRbd = useCallback(
    async (id, model = null) => {
      const full = await getRbd(id);
      const added = model ? graphWithModel(full.graph, model) : null;
      // The block just added is a change to the saved diagram: autosave keeps it.
      if (added) changedOnOpenRef.current = true;
      loadGraph(added ? added.graph : full.graph, full.id, full.name, full.updated_at || null, !!full.read_only);
      setModal(null);
      if (added) onModelAdded?.(plainName(model.name), added.wired);
    },
    [loadGraph, onModelAdded]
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
    setSavedRbdId(null);
    setSavedRbdName("");
    setSavedRbdUpdatedAt(null);
    setSavedRbdReadOnly(false);
    rebaseRef.current = true;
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
  const stepHistory = useCallback((which) => {
    const now = recordHistory(historyRef.current, saveGraphRef.current, rbdSaveSnapshot(saveGraphRef.current));
    const step = which === "undo" ? undoHistory(now) : redoHistory(now);
    if (!step) {
      putHistory(now);
      return;
    }
    putHistory(step.history);
    restoreGraph(step.state);
    setConnectHint(which === "undo" ? "Undone." : "Redone.");
  }, [putHistory, restoreGraph]);
  const undo = useCallback(() => stepHistory("undo"), [stepHistory]);
  const redo = useCallback(() => stepHistory("redo"), [stepHistory]);

  // Expand the sub-system blocks into their own blocks, wired as inside them (the server reads each
  // sub-system's RBD): what a repairable diagram and its Maintenance plan need. Unsaved until Save.
  const expandSubsystems = useCallback(async () => {
    const got = await expandRbdSubsystems(saveGraph);
    if (got.expanded?.length) applyGraph(got.graph);
    return got.notes || [];
  }, [saveGraph, applyGraph]);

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
  }, [setNodes, setEdges]);

  // Expose the live canvas to the AI assistant while the builder is mounted.
  useEffect(() => {
    return registerRbdCanvas({
      getGraph: () => ({ ...liveRef.current }),
      applyGraph,
    });
  }, [applyGraph]);

  // Load the saved RBD named in the route (once per id); a route with no id is
  // a fresh diagram — or one just imported from another tool's file, which
  // opens unsaved (Save keeps it, under the usual plan limits).
  useEffect(() => {
    if (rbdId && loadedRef.current !== rbdId) {
      loadedRef.current = rbdId;
      lastCalcRef.current = null; // another diagram: the last calculation was on the one before
      // A diagram that isn't there (a mistyped or old link) must not look
      // like an empty, lost diagram: the page says so instead.
      openRbd(rbdId, addModel).catch((err) => onLoadError?.(err));
    } else if (!rbdId && imported?.graph && loadedRef.current !== imported) {
      loadedRef.current = imported;
      lastCalcRef.current = null;
      loadGraph(imported.graph, null, imported.name || "");
    } else if (!rbdId && addModel && loadedRef.current !== addModel) {
      loadedRef.current = addModel;
      lastCalcRef.current = null;
      loadGraph(graphWithModel(null, addModel).graph, null, "");
      onModelAdded?.(plainName(addModel.name), true);
    }
  }, [rbdId, imported, openRbd, loadGraph, addModel, onModelAdded, onLoadError]);

  // Assign a non-repairable model (saved or from parameters) to the node the modal targets.
  const setNodeModel = useCallback(
    ({ model, repair, extras, label, n }) => {
      setNodes((nds) =>
        nds.map((node) =>
          node.id === modalNodeId
            ? { ...node, data: applyBlockExtras({
                ...node.data, model, ...(repair !== undefined ? { repair } : {}), ...(label ? { label } : {}),
                ...(n != null ? { n } : {}),
              }, extras) }
            : node
        )
      );
      setModal(null);
      setModalNodeId(null);
    },
    [setNodes, modalNodeId]
  );

  const closeMenu = useCallback(() => setMenu(null), []);

  // Keep the right-click menu on screen: after it mounts we know its size, so
  // clamp it into the viewport — which flips it up when it would run off the
  // bottom (and left when it would run off the right edge).
  const menuRef = useRef(null);
  useLayoutEffect(() => {
    const el = menuRef.current;
    if (!menu || !el) return;
    const gap = 8;
    const { width, height } = el.getBoundingClientRect();
    const left = Math.max(gap, Math.min(menu.x, window.innerWidth - width - gap));
    const top = Math.max(gap, Math.min(menu.y, window.innerHeight - height - gap));
    el.style.left = `${left}px`;
    el.style.top = `${top}px`;
  }, [menu]);

  // The canvas's menus, to the standard (menuStandard.js), drawn by the shared RowMenu: a block's
  // Open in the tree and Rename… on top, its edits in the middle, Delete… last after a line; the
  // canvas's adds; a link's Delete….
  // "Split into n blocks" on a Series / Parallel (n identical) block: its units as blocks
  // of their own, left selected, so a common-cause group (or a different model for one) can start
  // from them. The number doesn't change.
  const splitNode = (id) => {
    const node = nodes.find((x) => x.id === id);
    const count = Math.floor(Number(node?.data?.n ?? 2));
    const ids = [...Array.from({ length: count }, () => newId("component")), newId("knode")];
    const out = splitIdentical({ nodes, edges }, id, ids, EDGE_OPTIONS);
    if (!out) return;
    setNodes(out.nodes);
    setEdges(out.edges);
    fitWhenMeasured(out.nodes.filter((x) => out.units.includes(x.id)));
    setConnectHint(`Split ${blockName(node)} into ${count} blocks, selected. Optional: Common-cause group couples them by a shared cause; nothing changes unless you make one.`);
  };
  const splitItem = (id, node) => {
    const count = Math.floor(Number(node?.data?.n ?? 2));
    const repeated = nodes.some((x) => x.data?.repeat_of === id);
    const reason = !(count >= 2) ? "It has one unit: nothing to split."
      : repeated ? "It's drawn again elsewhere (a repeated block): remove the repeat first." : null;
    return { id: "node-split", label: `Split into ${count >= 2 ? count : "n"} blocks`, onSelect: () => splitNode(id),
             ...(reason ? { disabled: true, reason } : {}) };
  };

  const canvasMenuFor = () => {
    if (!menu) return [];
    if (menu.kind === "pane") {
      const flow = menu.flow;
      return buildMenu({
        adds: [
          { id: "add-component", label: "Add component", onSelect: () => addComponent(flow) },
          // In a network a junction is a point where lines meet (it never fails); a vote has no meaning there.
          { id: "add-junction", label: "Add junction", onSelect: () => addKNode(flow, 1, 2) },
          ...(network ? [] : [
            { id: "add-vote", label: "Add voting node (MooN)", onSelect: () => { setKnodeCtx({ mode: "add", flowPos: flow, n: 1 }); setModal("knode"); } },
          ]),
          // A standby group works in both: repairable, its units are each repaired (#156). So do
          // n-identical and sub-system blocks: their units are each repaired on their own.
          { id: "add-standby", label: "Add standby node", onSelect: () => addBlock("standby", flow) },
          repairable
            ? { id: "add-loadshare", label: "Add load-sharing node", disabled: true, reason: REPAIRABLE_GREYED }
            : { id: "add-loadshare", label: "Add load-sharing node", onSelect: () => addBlock("loadshare", flow) },
          { id: "add-series", label: "Add series node…", onSelect: () => askCount("series", flow) },
          { id: "add-parallel", label: "Add parallel node…", onSelect: () => askCount("parallel", flow) },
          { id: "add-subsystem", label: "Add sub-system", onSelect: () => addBlock("subsystem", flow) },
        ],
        actions: [{ id: "auto-arrange", label: "Auto-arrange", onSelect: () => autoLayout() }],
      });
    }
    if (menu.kind === "edge") {
      return buildMenu({ destroy: { id: "edge-delete", kind: "delete", onSelect: () => deleteEdge(menu.id) } });
    }
    // Connect to ›: a line from this block to the one picked (the way to wire
    // without dragging between dots, and on a phone).
    const connectItem = (from) => {
      const targets = connectTargets(nodes, edges, from);
      if (menu.nodeType === "output") return null;
      return targets.length
        ? { id: "node-connect", label: "Connect to", items: connectMenuItems(targets).map((tg) => (tg.more
          ? { id: "connect-more", label: tg.label, onSelect: () => setConnectFrom(from) }
          : { id: `connect-${tg.id}`, label: tg.label, onSelect: () => connectTo(from, tg.id) })) }
        : { id: "node-connect", label: "Connect to", disabled: true, reason: "It already feeds every block." };
    };
    if (menu.protectedNode) {
      return buildMenu({
        actions: [connectItem(menu.id)],
        destroy: { id: "node-delete", kind: "delete", disabled: true, reason: "Input and output can't be removed." },
      });
    }
    const id = menu.id;
    const node = nodes.find((nd) => nd.id === id);
    const t = menu.nodeType;
    const planned = treePlan?.blocks?.[originalId(nodes, id)];
    const path = planned ? treePositionPath(planned.position.id, repairable ? "maintenance" : "models") : null;
    const openTree = () => {
      const ev = { defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } };
      pane?.onOpenFull?.(ev, path);
      if (!ev.defaultPrevented) navigate(path);
    };
    return buildMenu({
      general: {
        open: path ? { id: "node-open", label: "Open in the tree", onSelect: openTree } : null,
        rename: { id: "node-rename", onSelect: () => rename.start(id) },
      },
      actions: [
        connectItem(id),
        ...(t === "component" || t === "series" || t === "parallel" ? [{ id: "node-model",
          // A repairable diagram's block has a failure model and a repair time (#1205 review).
          label: `${repairable ? "Edit failure and repair" : "Edit non-repairable model"}${menu.repeat ? " (original)" : ""}`,
          onSelect: () => { setModalNodeId(originalId(nodes, id)); setModal("lifemodel"); } }] : []),
        ...(t === "series" || t === "parallel" ? [{ id: "node-count", label: "Set count (n)…",
          onSelect: () => { setCountCtx({ nodeId: id, kind: node?.type, label: node?.data.label, n: node?.data.n ?? 2 }); setModal("count"); } },
          splitItem(id, node)] : []),
        ...(t === "knode" ? [{ id: "node-vote", label: "Edit vote (MooN)",
          onSelect: () => { setKnodeCtx({ mode: "edit", nodeId: id, n: node?.data.n ?? 1, inputs: inputCounts(getEdges())[id] || 0, label: node?.data.label || "" }); setModal("knode"); } }] : []),
        ...(t === "standby" ? [{ id: "node-standby", label: "Edit standby", onSelect: () => { setStandbyCtx({ nodeId: id, ...node?.data }); setModal("standby"); } }] : []),
        ...(t === "loadshare" ? [{ id: "node-loadshare", label: "Edit load-sharing", onSelect: () => { setLoadshareCtx({ nodeId: id, ...node?.data }); setModal("loadshare"); } }] : []),
        ...(t === "subsystem" ? [{ id: "node-subsystem", label: "Select RBD…", onSelect: () => { setSubsystemNodeId(id); setModal("subsystem"); } }] : []),
        { id: "node-status", label: "Status", items: [
          { id: "node-working", label: "Working (never fails)", checked: menu.state === "working", onSelect: () => setNodeState(id, "working") },
          { id: "node-failed", label: "Failed", checked: menu.state === "failed", onSelect: () => setNodeState(id, "failed") },
          { id: "node-clear", label: "Not set", checked: !menu.state, onSelect: () => setNodeState(id, null) },
        ] },
        ...(t === "component" && !repairable && !network ? [{ id: "node-repeat", label: "Repeat block", onSelect: () => repeatNode(id),
          title: "Draw the same component again elsewhere (e.g. one power supply feeding two trains): it works or fails in every place at once" }] : []),
        { id: "node-copy", label: "Copy (not wired in)", onSelect: () => cloneNode(id) },
      ],
      destroy: { id: "node-delete", kind: "delete", onSelect: () => deleteNode(id) },
    });
  };

  const onPaneContextMenu = useCallback(
    (event) => {
      event.preventDefault();
      setMenu({
        kind: "pane",
        x: event.clientX,
        y: event.clientY,
        flow: screenToFlowPosition({ x: event.clientX, y: event.clientY }),
      });
    },
    [screenToFlowPosition]
  );

  const onNodeContextMenu = useCallback((event, node) => {
    event.preventDefault();
    // A repeated block shows (and sets) its original's pinned state.
    const shown = liveRef.current.nodes.find((n) => n.id === originalId(liveRef.current.nodes, node.id));
    setMenu({
      kind: "node",
      x: event.clientX,
      y: event.clientY,
      id: node.id,
      nodeType: node.type,
      repeat: isRepeat(node),
      state: shown?.data?.state || null,
      protectedNode: node.deletable === false,
    });
  }, []);

  const onEdgeContextMenu = useCallback((event, edge) => {
    event.preventDefault();
    setMenu({ kind: "edge", x: event.clientX, y: event.clientY, id: edge.id });
  }, []);

  // Double-clicking a node opens its primary edit window (the same action the
  // right-click menu offers): the life-model editor for component/series/
  // parallel blocks, and the dedicated editor for knode/standby/sub-system.
  const onNodeDoubleClick = useCallback(
    (event, node) => {
      event.preventDefault();
      closeMenu();
      switch (node.type) {
        case "component":
        case "series":
        case "parallel":
          // A repeated block edits the component it repeats.
          setModalNodeId(originalId(liveRef.current.nodes, node.id));
          setModal("lifemodel");
          break;
        case "knode":
          setKnodeCtx({
            mode: "edit",
            nodeId: node.id,
            n: node.data?.n ?? 1,
            inputs: inputCounts(getEdges())[node.id] || 0,
            label: node.data?.label || "",
          });
          setModal("knode");
          break;
        case "standby":
          setStandbyCtx({ nodeId: node.id, ...node.data });
          setModal("standby");
          break;
        case "loadshare":
          setLoadshareCtx({ nodeId: node.id, ...node.data });
          setModal("loadshare");
          break;
        case "subsystem":
          setSubsystemNodeId(node.id);
          setModal("subsystem");
          break;
        default:
          break; // input/output have nothing to edit
      }
    },
    [closeMenu]
  );

  const deleteNode = useCallback(
    (id) => {
      setNodes((nds) => promoteRepeats(nds, [id]).filter((n) => n.id !== id));
      // A block in a series line: the line joins up again across the gap.
      setEdges((eds) => [...eds.filter((e) => e.source !== id && e.target !== id), ...bridgeEdges(eds, [id])]);
    },
    [setNodes, setEdges]
  );

  const deleteEdge = useCallback(
    (id) => setEdges((eds) => eds.filter((e) => e.id !== id)),
    [setEdges]
  );

  // Inline rename (#289): the block's right-click Rename, or select it and
  // press F2. A repeated block renames the block it repeats.
  const [renaming, setRenaming] = useState(null);
  const rename = useMemo(() => ({
    renaming,
    start: (id) => { closeMenu(); setRenaming(id); },
    cancel: () => setRenaming(null),
    commit: (id, label) => {
      const name = String(label || "").trim();
      if (name) {
        setNodes((nds) => {
          const target = originalId(nds, id);
          return nds.map((n) => (n.id === target ? { ...n, data: { ...n.data, label: name } } : n));
        });
      }
      setRenaming(null);
    },
  }), [renaming, closeMenu, setNodes]);
  useEffect(() => {
    if (tab !== "builder" || modal || renaming) return undefined;
    const onKey = (e) => {
      if (e.key !== "F2" || !ownsKey(e)) return;
      const el = e.target;
      if (el?.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el?.tagName) || el?.closest?.(".sel-trigger, .sel-menu")) return;
      const chosen = liveRef.current.nodes.filter((n) => n.selected && n.type !== "input" && n.type !== "output");
      // One block selected, or of several the one clicked last.
      const last = clickOrder.current.ids[clickOrder.current.ids.length - 1];
      const target = chosen.length === 1 ? chosen[0].id : chosen.some((n) => n.id === last) ? last : null;
      if (!target) return;
      e.preventDefault();
      rename.start(target);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [tab, modal, renaming, rename, ownsKey]);

  // Ctrl/⌘-Z undoes, Ctrl/⌘-Shift-Z (or Ctrl-Y) redoes. In a text box the box's own undo
  // works instead; with a dialog or menu open, nothing.
  useEffect(() => {
    if (tab !== "builder" || modal || renaming) return undefined;
    const onKey = (e) => {
      const which = historyKey(e);
      if (!which || isTyping(e) || !ownsKey(e) || hasOpenLayer(document)) return;
      e.preventDefault();
      stepHistory(which);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [tab, modal, renaming, ownsKey, stepHistory]);

  // F toggles full screen, on the same terms as C (not while typing, nor with
  // a menu or dialog open, nor with a modifier down: Cmd/Ctrl+F still finds).
  useEffect(() => {
    if (tab !== "builder" || modal || menu || renaming) return undefined;
    const onKey = (e) => {
      if (!isFullScreenKey(e) || hasOpenLayer(document) || e.target?.closest?.(".rbd-phases-pane")) return;
      // In the Explorer, F from outside the builder is the Explorer's own full screen.
      if (embedded && !shellRef.current?.contains(e.target)) return;
      e.preventDefault();
      toggleFull();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [tab, modal, menu, renaming, toggleFull, embedded]);

  // Delete and Backspace remove what's selected. React Flow listens on the whole document; in the
  // Explorer that would take a block off the diagram for a key pressed in the tree, so there the
  // builder listens itself, on the same terms as C.
  useEffect(() => {
    if (!embedded || tab !== "builder" || modal || menu || renaming) return undefined;
    const onKey = (e) => {
      if (e.key !== "Delete" && e.key !== "Backspace") return;
      if (e.metaKey || e.ctrlKey || e.altKey || isTyping(e) || !ownsKey(e) || hasOpenLayer(document)) return;
      const chosenNodes = getNodes().filter((n) => n.selected);
      const chosenEdges = getEdges().filter((x) => x.selected);
      if (!chosenNodes.length && !chosenEdges.length) return;
      e.preventDefault();
      deleteElements({ nodes: chosenNodes, edges: chosenEdges });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [embedded, tab, modal, menu, renaming, ownsKey, getNodes, getEdges, deleteElements]);

  // "+ Add block" (#299): the block lands in the middle of the canvas in view,
  // a step down and right of the last one so a few in a row don't stack.
  const addOffset = useRef(0);
  const centrePos = useCallback(() => {
    const r = wrapper.current?.getBoundingClientRect();
    if (!r) return undefined;
    const step = (addOffset.current++ % 5) * 40;
    const p = screenToFlowPosition({ x: r.left + r.width / 2, y: r.top + r.height / 2 });
    return clearSpot(nodes, { x: p.x - 80 + step, y: p.y - 30 + step });
  }, [screenToFlowPosition, nodes]);

  // "+ Add block" in place (#282): with a block, a line of blocks or a
  // connection selected, the new component is wired in — after the block or
  // on the connection (in series), or alongside the block or line (in
  // parallel, merged through a junction; a network shares the connections).
  // It becomes the selection.
  const inPlace = useMemo(() => inPlaceItems(nodes, edges, { repeats: !repairable && !network }), [nodes, edges, repairable, network]);
  const gathering = useMemo(() => (network ? null : gatherable(nodes)), [nodes, network]);
  const unwired = useMemo(() => unwiredBlocks(nodes, edges), [nodes, edges]);
  const addInPlace = useCallback((key) => {
    const choice = inPlaceItems(nodes, edges, { repeats: !repairable && !network });
    const item = choice?.items.find((i) => i.key === key);
    if (!item || item.reason) return;
    if (key === "repeat") {
      // The same unit drawn again (a linked copy), left unwired below it: it goes where the unit
      // appears again (the second train), never beside itself, so there's nothing to guess.
      const copy = makeRepeat(nodes, choice.ids[0], newId("component"));
      if (!copy) return;
      const spot = clearSpot(nodes, copy.position);
      const placed = { ...copy, position: spot, ...HORIZONTAL };
      setNodes([...nodes.map((x) => (x.selected ? { ...x, selected: false } : x)), { ...placed, selected: true }]);
      fitWhenMeasured([placed]);
      setConnectHint(`Added ↺ ${copy.data.label}, the same unit drawn again: it works or fails everywhere it's drawn. `
        + "Connect it where the unit appears again (for example, into the second train).");
      return;
    }
    const n = idRef.current++;
    // Alongside one block: a copy of it (model and all), the usual "another
    // of these" redundancy; anything else starts as an empty component.
    const copy = key === "alongside" ? copyForAlongside(nodes, choice.ids[0], newId(nodes.find((x) => x.id === choice.ids[0])?.type || "component")) : null;
    const block = copy ? { ...copy, ...HORIZONTAL } : {
      id: `c${n}`,
      type: "component",
      data: { label: `Component ${n}`, model: null, ...(repairable && allInstant(nodes) ? { instant_repair: true } : {}) },
      position: { x: 0, y: 0 },
      ...HORIZONTAL,
    };
    const graph = { nodes, edges };
    // "beside" and "bypass" are a new, different block in parallel; "alongside" a copy.
    const out = key === "after" ? insertAfter(graph, choice.ids[0], block)
      : key === "split" ? insertOnEdge(graph, choice.edge, block)
      : insertAlongside(graph, choice.ids, block, { junctionId: newId("knode"), junctions: !network });
    setNodes(out.nodes);
    setEdges(out.edges.map((e) => (e.type ? e : { ...EDGE_OPTIONS, ...e })));
    // The canvas is as tall as the diagram: fit it again with the new block in.
    fitWhenMeasured([block]);
    const name = (id) => nodes.find((x) => x.id === id)?.data?.label || "the block";
    setConnectHint(
      key === "after" ? `Added ${block.data.label} after ${name(choice.ids[0])}, in series. ${BESIDE_HINT}`
        : key === "split" ? `Added ${block.data.label} on the line, in series. ${BESIDE_HINT}`
        : key === "beside" ? `Added ${block.data.label} beside ${name(choice.ids[0])}, in parallel: either one is enough. Give it its model.`
        : key === "alongside" ? `Added ${block.data.label}, a copy of ${name(choice.ids[0])}, beside it in parallel: a separate unit with its own failures. If it's the same unit drawn twice (one supply feeding two trains), use Repeat it elsewhere instead.`
        : `Added ${block.data.label} beside the ${choice.ids.length} selected blocks, in parallel.`
    );
  }, [nodes, edges, repairable, network, newId, setNodes, setEdges, fitWhenMeasured]);

  // "+ Add block > Parallel" on a repairable diagram: a block for n identical units can't go there
  // (each unit is repaired on its own), so two components side by side through a junction, each
  // its own block to give a failure and repair model.
  const addPairFromMenu = useCallback(() => {
    const instant = repairable && allInstant(nodes) ? { instant_repair: true } : {};
    const i = idRef.current;
    idRef.current += 2;
    const mk = (k) => ({ id: `c${i + k}`, type: "component", data: { label: `Component ${i + k}`, model: null, ...instant },
      position: { x: 0, y: 0 }, ...HORIZONTAL });
    const a = mk(0);
    const b = mk(1);
    const out = addParallelPair({ nodes, edges }, a, b, { junctionId: newId("knode"), look: EDGE_OPTIONS, pos: centrePos() });
    setNodes(out.nodes);
    setEdges(out.edges.map((e) => (e.type ? e : { ...EDGE_OPTIONS, ...e })));
    fitWhenMeasured([a, b]);
    setConnectHint(out.wired
      ? `Added ${a.data.label} and ${b.data.label} side by side (1 of 2 needed). Give each its failure and repair.`
      : `Added ${a.data.label} and ${b.data.label} side by side, joined at a junction (1 of 2 needed). Connect what feeds them and what the junction feeds.`);
  }, [nodes, edges, repairable, newId, centrePos, setNodes, setEdges, fitWhenMeasured]);

  // "+ Add block" (any kind: a component, a junction, a voting node, a
  // standby group, load-sharing, series or parallel of n, a sub-system) is
  // wired in the same way (wireNewBlock): after the one selected block or on
  // the one selected connection, between Input and Output on a new diagram,
  // or last in series before Output. Only when none of those applies does it
  // land unwired in the middle of the canvas, with how to connect it.
  const placeNew = useCallback((block, name) => {
    const label = name || block.data?.label || "the block";
    const out = wireNewBlock({ nodes, edges }, block, EDGE_OPTIONS);
    if (!out) {
      dropBlock(block, centrePos());
      setConnectHint(`Added ${label}, not connected yet. ${WIRING_HINT}`);
      return;
    }
    setNodes(out.nodes);
    setEdges(out.edges);
    fitWhenMeasured([block]);
    const name2 = (id) => blockName(nodes.find((x) => x.id === id) || { id });
    setConnectHint(
      out.how === "branches" ? `Added ${label} with the ${out.count} selected blocks wired into it, side by side.`
        : out.how === "after" ? `Added ${label} after ${name2(out.target)}, in series. ${BESIDE_HINT}`
        : out.how === "split" ? `Added ${label} on the line, in series.`
        : out.how === "first" ? `Added ${label} between Input and Output, in series.`
        : `Added ${label} last in series, before Output. Select a block or a line first to put it elsewhere.`
    );
  }, [nodes, edges, dropBlock, centrePos, setNodes, setEdges, fitWhenMeasured]);

  placeNewRef.current = placeNew;

  // "Standby group" with two or more components selected wraps them, as Junction and Voting node
  // gather theirs: the first is the duty unit, the rest its spares, in their place on the diagram.
  // Anything else selected (or nothing): a new empty standby block, wired in as any block is.
  const standbyWraps = gathering
    ? wrapInStandby({ nodes, edges }, gathering, { id: "probe", type: "standby", data: {}, position: { x: 0, y: 0 } })
    : null;
  const addStandbyFromMenu = useCallback(() => {
    const block = makeBlock("standby");
    // The duty unit is the one clicked first, when they were clicked one at a time.
    const order = clickOrder.current;
    const ids = gathering && order.ordered && order.ids.length === gathering.length
      && gathering.every((id) => order.ids.includes(id)) ? order.ids : gathering;
    const out = ids ? wrapInStandby({ nodes, edges }, ids, block, { repairable }) : null;
    if (!out) {
      placeNew(block, "a standby group");
      return;
    }
    setNodes(out.nodes);
    setEdges(out.edges.map((e) => (e.type ? e : { ...EDGE_OPTIONS, ...e })));
    // The units are one block now: a common-cause group loses them (and goes, left with one).
    const gone = new Set(gathering);
    setCcfGroups((prev) => prev.map((g) => ({ ...g, members: (g.members || []).filter((m) => !gone.has(m)) }))
      .filter((g) => g.members.length >= 2));
    fitWhenMeasured([out.nodes.find((n) => n.id === block.id)]);
    const [duty, ...spares] = out.units;
    setConnectHint(`${out.units.join(" and ")} are now one cold standby block: ${duty} on duty, ${spares.join(", ")} `
      + `${spares.length === 1 ? "the spare" : "the spares"}${out.differ && repairable ? `, all on ${duty}'s life and repair` : ""}.`);
  }, [gathering, nodes, edges, repairable, makeBlock, placeNew, setNodes, setEdges, fitWhenMeasured]);

  const addComponentFromMenu = useCallback(() => {
    const n = idRef.current++;
    placeNew({
      id: `c${n}`,
      type: "component",
      data: { label: `Component ${n}`, model: null, ...(repairable && allInstant(nodes) ? { instant_repair: true } : {}) },
      position: { x: 0, y: 0 },
      ...HORIZONTAL,
    });
  }, [nodes, repairable, placeNew]);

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

  // "Repaired instantly", once for the whole diagram (#299).
  const everyInstant = useMemo(() => allInstant(nodes), [nodes]);
  const toggleAllInstant = useCallback(() => {
    setNodes((nds) => setInstantRepair(nds, !allInstant(nds)));
  }, [setNodes]);

  // The maintenance groups the blocks name (#157), for the group pickers.
  const groupNames = useMemo(
    () => [...new Set(nodes.map((n) => n.data?.maintenance_group).filter(Boolean))].sort(),
    [nodes]
  );

  // Common-cause: id -> beta (for the node badge), and the currently-selected
  // component nodes (the candidates for a new group).
  const ccfMap = useMemo(() => {
    const m = {};
    for (const g of ccfGroups) for (const id of g.members || []) m[id] = chipValue(g);
    return m;
  }, [ccfGroups]);
  const selectedComponentIds = useMemo(
    // A repeated block is its original, not another member.
    () => nodes.filter((n) => n.selected && n.type === "component" && !isRepeat(n)).map((n) => n.id),
    [nodes]
  );
  // The Common-cause group button: only for blocks on parallel paths (redundant ones), never a series pair.
  const ccfOffered = useMemo(
    () => selectedComponentIds.length >= 2 && onParallelPaths(nodes, edges, selectedComponentIds),
    [selectedComponentIds, nodes, edges]
  );
  // What the Common-cause group button is, on press (EDU-J03: it appeared after a split and said nothing).
  const ccfTip = useTip();
  const labelFor = (id) => nodes.find((n) => n.id === id)?.data?.label || id;
  // The Maintenance plan: open it (on one block, from its dialog), edit a block's data in it, and
  // fit the diagram again once the canvas has given the plan its room.
  const refitSoon = useCallback(() => {
    window.setTimeout(() => fitView(fitOptionsFor(wrapper.current?.clientWidth || window.innerWidth, embedded)), 80);
  }, [fitView, embedded]);
  const togglePlan = useCallback((on) => {
    setPlanOpen((was) => (typeof on === "boolean" ? on : !was));
    refitSoon();
  }, [refitSoon]);
  const openPlanFor = useCallback((id) => {
    setNodes((nds) => nds.map((n) => (n.selected === (n.id === id) ? n : { ...n, selected: n.id === id })));
    togglePlan(true);
  }, [setNodes, togglePlan]);
  const setPlanNode = useCallback((id, data) => {
    setNodes((nds) => nds.map((n) => (n.id === id ? { ...n, data } : n)));
  }, [setNodes]);
  const clearSelection = useCallback(() => {
    setNodes((nds) => nds.map((n) => (n.selected ? { ...n, selected: false } : n)));
  }, [setNodes]);
  // A network's connections are drawn without arrows (#160).
  const flowEdges = useMemo(() => (network ? undirectedEdges(edges) : edges), [network, edges]);

  const openCcfForSelection = () => {
    if (selectedComponentIds.length < 2) return;
    // A block can be in only one group: blocks already in one edit that group (joined with
    // the rest of the selection, or with each group they're in), never a second, overlapping one.
    const overlap = ccfOverlap(ccfGroups, selectedComponentIds);
    if (overlap) {
      const [g, ...rest] = overlap.existing;
      setCcfCtx({ members: overlap.members, beta: g.beta, basis: g.basis, mgl: g.mgl, alpha: g.alpha,
                  testing: g.testing, shocks: g.shocks, groupId: g.id, mergeIds: rest.map((x) => x.id),
                  notice: ccfOverlapNotice(overlap, labelFor) });
    } else {
      setCcfCtx({ members: selectedComponentIds, beta: 0.1 });
    }
    setModal("ccf");
  };
  // A group keeps a basis only when it isn't the rate (the default, #210), and
  // only its own model's settings: MGL's letters (#84) or the alpha factors (ccfModels.js).
  const submitCcf = (answer) => {
    setCcfGroups((prev) => {
      if (ccfCtx?.groupId) {
        const merged = new Set(ccfCtx.mergeIds || []);
        return prev
          .filter((g) => !merged.has(g.id))
          .map((g) => (g.id === ccfCtx.groupId ? groupWith({ ...g, members: ccfCtx.members }, answer) : g));
      }
      const id = `ccf-${Date.now().toString(36)}-${Math.round(Math.random() * 1e4)}`;
      return [...prev, groupWith({ id, members: ccfCtx.members }, answer)];
    });
    setModal(null);
    setCcfCtx(null);
  };
  const editCcf = (g) => {
    setCcfCtx({ members: g.members, beta: g.beta, basis: g.basis, mgl: g.mgl, alpha: g.alpha, testing: g.testing, shocks: g.shocks, groupId: g.id });
    setModal("ccf");
  };
  const removeCcf = (gid) => setCcfGroups((prev) => prev.filter((g) => g.id !== gid));

  // The Phased mission pane beside the canvas (wide screens): the canvas then fills the stage's
  // height rather than sizing itself to the diagram, so the pane has room.
  const phasesSide = phasesOpen && !network && !phone;
  const canvasSized = !!canvasH && !full && !(planOpen && repairable) && !phasesSide;

  return (
    <RbdUnitContext.Provider value={rbdUnit}>
    <RbdCountedContext.Provider value={countedMeasures}>
    <RbdRepairableContext.Provider value={repairable}>
    <RbdCcfContext.Provider value={ccfMap}>
    <RbdRenameContext.Provider value={rename}>
    <RbdVoteFixContext.Provider value={savedRbdReadOnly ? null : fixVote}>
    <div className="rbd-shell" ref={shellRef}>
    {/* Beside the tree (no page title, and no pane heading on a wide screen) the diagram's name
        is the pane's title. */}
    {embedded && pane && (
      <h2 className="rbd-pane-title" title={savedRbdName || undefined}>{(savedRbdName || "").replace(SAMPLE_SUFFIX, "") || "Untitled RBD"}</h2>
    )}
    {/* The tabs on the page, the selected tab's panel in the card under them (Tabs.md, "Where tabs
        go"); in the Explorer's pane the pane is the frame, so no card. */}
    <Tabs tabs={RBD_TABS} value={tab} onChange={setTab} label="Diagram views" className="rbd-tabs" />
    <div className={embedded ? "rbd-panels" : cardClass({ className: "rbd-panels rbd-card" })}>
    <div
      ref={builderRef}
      className={"rbd-builder" + (full ? " is-full" : "") + (planOpen && repairable ? " has-plan" : "") + builderWidthClass(builderW)}
      style={{ display: tab === "builder" ? undefined : "none" }}
      role={full ? "region" : undefined}
      aria-label={full ? "Diagram editor, full screen" : undefined}
    >
    {/* One toolbar row above the canvas (docs/design-system/components/RbdToolbar.md): the
        building tools on the left (+ Add block, the one primary; Undo, Redo; the diagram's
        settings), what it's doing in the middle, and its state and the rest on the right (saved,
        the check, Full screen, ⋯). One row at every width: as space runs short Full screen, then
        Undo and Redo, move into ⋯ and the status and check show their icon alone. */}
    <div className="rbd-toolbar">
      <div className="rbd-tb-tools">
      {/* Add a block without right-clicking (#299); on a phone the only way. */}
      <ToolbarMenu label={<span><span aria-hidden="true">+</span><span className="rbd-add-word"> Add block</span></span>} title="Add block: wired in after or alongside what's selected, or in the middle of the canvas"
                   aria="Add block" className="rbd-add-menu" wt="rbd-add" look="sm">
        {/* In place first, when something is selected (#282); then anywhere. */}
        {inPlace && (
          <>
            {inPlace.name && <p className="rbd-menu-note text-muted xs">Next to {inPlace.name}:</p>}
            {inPlace.items.map((i) => (
              <button key={i.key} className="ovm-item" disabled={!!i.reason} title={i.reason ? undefined : i.title || undefined}
                      onClick={() => addInPlace(i.key)}>
                {i.label}
                {i.reason && <span className="ovm-why">{i.reason}</span>}
              </button>
            ))}
            <div className="rbd-menu-sep" role="separator" />
          </>
        )}
        <button className="ovm-item" onClick={addComponentFromMenu}>Component</button>
        {/* With two or more blocks selected, a junction or vote gathers them as its branches. */}
        <button className="ovm-item" onClick={() => placeNew(makeKNode(1, gathering ? gathering.length : 2), "a junction")}
                title={network ? "A point where lines meet: every line connected to it is joined, and it never fails"
                  : gathering ? `The ${gathering.length} selected blocks become branches into it, side by side: any one is enough`
                  : "Merge parallel branches back into one — any branch is enough"}>
          {gathering ? `Junction joining the ${gathering.length} selected` : "Junction"}
        </button>
        {/* A vote has no meaning in a network (any working path joins the terminals), so it isn't offered there. */}
        {!network && <button className="ovm-item" onClick={() => {
          setKnodeCtx({ mode: "add", wire: true, n: 1, ...(gathering ? { inputs: gathering.length } : {}) });
          setModal("knode");
        }} title={gathering ? `The ${gathering.length} selected blocks become its branches, side by side; you set how many must work`
          : "A k-of-n vote: select the blocks that vote first, and they're wired into it"}>
          {gathering ? `Voting node over the ${gathering.length} selected…` : "Voting node (MooN)…"}
        </button>}
        <button className="ovm-item" onClick={addStandbyFromMenu}
                title={standbyWraps ? `The ${standbyWraps.count} selected become one standby block in their place: the first on duty, the rest its spares`
                  : "A duty unit with spares that start when it fails"}>
          {standbyWraps ? `Standby group of the ${standbyWraps.count} selected` : "Standby group"}
        </button>
        {repairable && (
          <button className="ovm-item" onClick={addPairFromMenu}
                  title="Two components side by side through a junction: either one keeps the system up. Each is repaired on its own">
            Parallel (two units, 1 of 2)
          </button>
        )}
        {/* On a repairable diagram load-sharing is shown greyed, with why, rather than vanishing. */}
        {[["loadshare", "Load-sharing"], ["series", "Series (n identical)"], ["parallel", "Parallel (n identical)"],
          ["subsystem", "Sub-system"]].map(([kind, text]) => {
          const greyed = repairable && kind === "loadshare";
          return (
            <button key={kind} className="ovm-item" disabled={greyed}
                    onClick={() => (BLOCK_TYPES[kind]?.count ? askCount(kind)
                      : placeNew(makeBlock(kind), `a ${text.toLowerCase().replace(/ \(.*\)$/, "")} block`))}>
              {BLOCK_TYPES[kind]?.count ? `${text}…` : text}
              {greyed && <span className="ovm-why">{REPAIRABLE_GREYED}</span>}
            </button>
          );
        })}
      </ToolbarMenu>
      <div className="rbd-tb-history rbd-tb-history-bar" role="group" aria-label="Undo and redo" data-steps={`${history.past.length}/${history.future.length}`}>
        <button type="button" className="ghost sm rbd-icon-btn" onClick={undo} disabled={!canUndo(history) && !dirtySinceStep}
                aria-label="Undo" title="Undo (Ctrl+Z, ⌘Z on a Mac)"><UndoIcon /></button>
        <button type="button" className="ghost sm rbd-icon-btn" onClick={redo} disabled={!canRedo(history)}
                aria-label="Redo" title="Redo (Ctrl+Shift+Z, ⌘⇧Z on a Mac)"><RedoIcon /></button>
      </div>
      <DiagramSettings
        unit={rbdUnit}
        onUnit={setRbdUnit}
        kind={repairable ? "repairable" : network ? "network" : "non"}
        onKind={setMode}
        network={network}
        safety={repairable && !!policies.safety_function}
        onSafety={setSafety}
        sil={policies.target_sil}
        onSil={() => setModal("safety")}
        repairable={repairable}
        planOpen={planOpen}
        onPlan={togglePlan}
      />
        {/* Common-cause groups: a chip that drops the list beneath it. */}
        {ccfGroups.length > 0 && (
          <div className="rbd-ccf-menu">
            <Chip
              className={ccfListOpen ? "open" : ""}
              onClick={() => setCcfListOpen((o) => !o)}
              title="Common-cause groups in this diagram"
            >
              ⚭ {ccfGroups.length}<span className="rbd-ccf-text"> common-cause group{ccfGroups.length === 1 ? "" : "s"}</span>
            </Chip>
            {ccfListOpen && (
              <div className="rbd-ccf-list">
                <div className="rbd-ccf-list-h">Common-cause groups</div>
                {ccfGroups.map((g) => (
                  <div className="rbd-ccf-row" key={g.id}>
                    <span className="rbd-ccf-row-members" title={(g.members || []).map(labelFor).join(", ")}>
                      {(g.members || []).map(labelFor).join(" · ")}
                    </span>
                    <button className="rbd-ccf-row-beta" onClick={() => editCcf(g)} title="Edit the group's model">{groupSummary(g, unitInText(rbdUnit || ""), formatPercent)}</button>
                    <button className="rbd-ccf-row-x" onClick={() => removeCcf(g.id)} title="Ungroup" aria-label="Ungroup">×</button>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
      <datalist id="rbd-time-units">
        {TIME_UNITS.map((u) => (
          <option value={u} key={u} />
        ))}
      </datalist>
      {/* What an action just did: the toolbar's Toast, gone after a moment. */}
      <Toast placement="toolbar" message={connectHint} duration={2600} onClose={() => setConnectHint("")} />
      <div className="rbd-toolbar-actions">
        {/* In full screen the page's title is out of sight: the diagram's name shows here. */}
        {full && <span className="rbd-full-name">{(savedRbdName || "").replace(SAMPLE_SUFFIX, "") || "Untitled RBD"}</span>}
        <span className={`rbd-save-status is-${saveStatus.tone}`} title={saveStatus.title} role="status">
          <SaveIcon kind={saveStatus.icon} />
          <span className="rbd-save-text">{saveStatus.text}</span>
        </span>
        {saveStatus.action === "retry" && (
          <button type="button" className="link rbd-save-retry" onClick={() => saverRef.current.retry()}>Retry</button>
        )}
        {saveStatus.action === "copy" && (
          <button type="button" className="link rbd-save-retry rbd-save-copy" onClick={() => setModal("saveasnew")}>Save a copy…</button>
        )}
        <ValidationStatus
          validation={validation}
          stale={validationStale}
          validating={validating}
          onValidate={runValidate}
          onOpenBlock={openBlockModel}
          onMakeRepeat={savedRbdReadOnly || repairable || network ? null : makeRepeatOf}
          onSeparate={savedRbdReadOnly || repairable || network ? null : keepSeparate}
          onAllNeeded={savedRbdReadOnly || network ? null : keepAllNeeded}
        />
        {/* The explicit Save: a diagram not saved yet, a sample (a copy), or autosave turned off. */}
        {!autosave && (
          <button type="button" className="secondary sm rbd-save-main" onClick={quickSave}>
            {savedRbdId && !savedRbdReadOnly && savedRbdName.trim() ? "Save" : savedRbdReadOnly ? "Save a copy…" : "Save…"}
          </button>
        )}
        <FullScreenButton ref={fullBtnRef} full={full} onClick={toggleFull} base="ghost sm"
                          className={full ? "" : "rbd-icon-btn is-icon rbd-tb-full"} />
        <ToolbarMenu label={<MoreIcon />} title="More" aria="More" caret={false} look="ghost sm" triggerRef={moreBtnRef}>
          {/* What a narrow toolbar had no room for (shown by the builder's width, rbdEditorLayout.js). */}
          {!full && (
            <button className="ovm-item rbd-mi-tight" onClick={toggleFull} aria-keyshortcuts="F" title="Full screen (F)">Full screen</button>
          )}
          <button className="ovm-item rbd-mi-cramped" onClick={undo} disabled={!canUndo(history) && !dirtySinceStep}>Undo</button>
          <button className="ovm-item rbd-mi-cramped" onClick={redo} disabled={!canRedo(history)}>Redo</button>
          {/* A cramped toolbar has no room for the status's "Save a copy…": it is here instead. */}
          {saveStatus.action === "copy" && !savedRbdId && (
            <button className="ovm-item rbd-mi-cramped" onClick={() => setModal("saveasnew")}>Save a copy…</button>
          )}
          <div className="rbd-menu-sep rbd-mi-tight" role="separator" />
          {savedRbdId && (
            <button className="ovm-item" onClick={() => setModal("saveasnew")}>Save as new…</button>
          )}
          {/* Autosave starts once the diagram has been saved and named: before that the item says so,
              rather than a tick beside "Not saved yet". */}
          <button className="ovm-item" role="menuitemcheckbox" aria-checked={!!autosavePref} onClick={toggleAutosave}
                  title="Save each change a moment after you make it. For all your diagrams; also in Settings.">
            {autosavePref && autosaveHeld && !autosave
              ? "Autosave ✓ (waits until you save the applied design)"
              : autosavePref && !autosave
              ? "Autosave ✓ (starts after the first save)"
              : `Autosave${autosavePref ? " ✓" : ""}`}
          </button>
          <div className="rbd-menu-sep" role="separator" />
          <button className="ovm-item" onClick={autoLayout}>Auto-arrange</button>
          {!network && (
            <button
              className="ovm-item"
              onClick={() => setPhasesOpen(true)}
              title={repairable ? "Its next mission through phases, with no repairs during it: each phase with its own duration and the blocks it needs"
                : "A mission through phases (take-off, cruise, landing), each with its own duration and the blocks it needs"}
            >
              Phased mission…{mission.phases?.length ? " ✓" : ""}
            </button>
          )}
          {repairable && (
            <button
              className="ovm-item"
              role="menuitemcheckbox"
              aria-checked={everyInstant}
              onClick={toggleAllInstant}
              title={everyInstant
                ? "Every block is repaired instantly: it still fails and costs, but is never down. Click to use each block's repair time again."
                : "Repair every block instantly — it still fails and costs, but is never down (e.g. proof-tested channels, or no repair-time data). Each block's repair time is kept for later."}
            >
              Every block repaired instantly{everyInstant ? " ✓" : ""}
            </button>
          )}
          {repairable && (
            <button
              className="ovm-item"
              onClick={() => setModal("costs")}
              title={
                diagramCosts?.downtime_rate != null
                  ? `System downtime costs ${formatNumber(diagramCosts.downtime_rate)} per ${(unitInText(rbdUnit) || "time unit").replace(/s$/, "")}`
                  : "System downtime cost and ownership horizon (block costs are on each block)"
              }
            >
              Costs…{diagramCosts ? " ✓" : ""}
            </button>
          )}
          {repairable && (
            <button
              className="ovm-item"
              onClick={() => setModal("crews")}
              title="Repair crews shared by the blocks, and maintenance groups' set-up costs"
            >
              Crews and groups…
              {policies.repair_crews?.crews
                ? ` (${policies.repair_crews.crews} crew${policies.repair_crews.crews === 1 ? "" : "s"})`
                : ""}
            </button>
          )}
          <button
            className="ovm-item"
            onClick={() => setModal("safety")}
            title="A safety instrumented function: report PFDavg and the SIL"
          >
            Safety function…{repairable && policies.safety_function ? " ✓" : ""}
          </button>
          {/* The saved diagram as a script or a RePyability file. Shown before
              it's saved too, greyed, with the reason under it. */}
          {[
            ["python", "Download as Python", PYTHON_EXPORT_TIP],
            ["json", "Download as RePyability JSON", JSON_EXPORT_TIP],
          ].map(([kind, label, tip]) => (
            <button
              key={kind}
              className="ovm-item"
              onClick={() => exportAs(kind)}
              disabled={!savedRbdId || !!exporting}
              aria-describedby={savedRbdId ? undefined : `rbd-dl-why-${kind}`}
              title={savedRbdId ? tip : undefined}
            >
              {exporting === kind ? "Preparing…" : label}
              {!savedRbdId && <span id={`rbd-dl-why-${kind}`} className="ovm-why">Save first</span>}
            </button>
          ))}
          {pane?.fullPath && (
            <Link className="ovm-item" to={pane.fullPath} onClick={(e) => pane.onOpenFull?.(e, pane.fullPath)}>Open full page</Link>
          )}
        </ToolbarMenu>
        {pane?.onClose && (
          <IconButton onClick={pane.onClose} label={pane.closeLabel || "Close"} title="Back to the table (Esc)"><CloseIcon /></IconButton>
        )}
      </div>
      {/* In full screen, Exit is the toolbar's last button, always on show.
          (The way in is on the canvas's corner: the toolbar is full.) */}
    </div>
    {askUnit && !savedRbdId && (
      <div className="rbd-unit-ask" role="group" aria-label="Time unit for this diagram">
        <span>Times in this diagram are in</span>
        <Select className="rbd-unit-ask-select" ariaLabel="Time unit" value={TIME_UNITS.includes(rbdUnit) ? rbdUnit : ""}
                placeholder={rbdUnit || "Choose a unit"}
                options={TIME_UNITS} searchable={false}
                onChange={(v) => { setRbdUnit(v); setAskUnit(false); setConnectHint(`Times are in ${v.toLowerCase()}. Change it any time in Diagram settings.`); }} />
        <span className="text-muted sm">Every block's times use it; change it any time in Diagram settings.</span>
        <button type="button" className="ghost sm" onClick={() => setAskUnit(false)}>Keep {unitInText(rbdUnit) || "it"}</button>
      </div>
    )}
    {/* The canvas, and beside it the Phased mission pane while it's open (RbdMission.css: without
        the pane the stage draws no box of its own). On a phone the pane is a sheet over the screen. */}
    <div className={"rbd-stage" + (phasesSide ? " has-side" : "")}>
    <div
      className={"rbd-canvas" + (canvasSized ? " is-sized" : "")}
      data-wt="rbd-canvas"
      ref={wrapper}
      style={canvasSized ? { height: canvasH } : undefined}
    >
      <ReactFlow
        nodes={nodes}
        edges={flowEdges}
        nodeTypes={nodeTypes}
        onNodesChange={handleNodesChange}
        onEdgesChange={onEdgesChangeVotes}
        onSelectionChange={onSelectionChange}
        onConnect={onConnect}
        onPaneContextMenu={onPaneContextMenu}
        onNodeContextMenu={onNodeContextMenu}
        onNodeDoubleClick={onNodeDoubleClick}
        onEdgeContextMenu={onEdgeContextMenu}
        onPaneClick={closeMenu}
        onMoveStart={(e) => {
          if (e) movedRef.current = true; // a drag, wheel or pinch (a fit has no event)
          closeMenu();
        }}
        deleteKeyCode={embedded ? null : ["Backspace", "Delete"]}
        // Shift-click adds to the selection (as the hints/guides say), alongside
        // the platform Cmd/Ctrl. Shift-drag still box-selects.
        multiSelectionKeyCode={["Meta", "Control", "Shift"]}
        defaultEdgeOptions={EDGE_OPTIONS}
        fitView
        fitViewOptions={fitOptionsFor(typeof window !== "undefined" ? window.innerWidth : 0, embedded)}
        minZoom={0.2}
        proOptions={{ hideAttribution: true }}
      >
        <Panel position="top-center" className="rbd-float-panel">
        {ccfOffered && (
          <div className="rbd-toolbar-float rbd-ccf-float">
            <div className="cluster">
              <button className="secondary sm ccf" onClick={openCcfForSelection}
                      title="Couple these redundant components by a shared failure cause">
                ⚭ Common-cause group ({selectedComponentIds.length})
              </button>
              <TipButton tip={CCF_TIP} about="Common-cause groups" state={ccfTip} />
            </div>
            {ccfTip.open && <div className="rbd-ccf-tip"><TipText tip={CCF_TIP} state={ccfTip} className="m-0" /></div>}
          </div>
        )}
        </Panel>
        <Background gap={22} />
        <Controls showInteractive={false} onFitView={() => fitWhenMeasured()} />
        {/* Only for a large diagram (#314): on a small one it covers blocks. */}
        {nodes.length > 15 && <MiniMap pannable zoomable />}
      </ReactFlow>

      {menu && (
        <RowMenu items={canvasMenuFor()} at={{ x: menu.x, y: menu.y }} anchorId={null} onClose={closeMenu}
                 label={menu.kind === "pane" ? "Add to the diagram" : menu.kind === "edge" ? "Actions for the link" : "Actions for the block"}
                 onChoose={(id) => {
                   const find = (list) => {
                     for (const it of list) {
                       if (it.id === id && it.onSelect) return it;
                       const got = it.items && find(it.items);
                       if (got) return got;
                     }
                     return null;
                   };
                   find(canvasMenuFor())?.onSelect();
                 }} />
      )}

      {/* How to connect, while anything isn't (#314): until the first line, and
          for as long as a block is left unwired. It names both ways with a mouse
          (drag from a dot; select two and press C) and the way on a touch screen
          (tap a dot, then another). What an action did flashes in the toolbar,
          off the canvas, so it never covers the blocks it talks about. */}
      {(edges.length === 0 || unwired.length > 0) && (
        <div className="rbd-hint text-muted sm" role="note">
          <span className="rbd-hint-mouse">
            {edges.length === 0 ? "Add blocks with + Add block · " : `${unwiredText(unwired.length)} · `}
            To connect: drag from a block's dot to another's, or select two blocks and press C · or right-click › Connect to
            {" · "}{PARALLEL_HINT}
          </span>
          <span className="rbd-hint-touch">
            {edges.length === 0 ? "" : `${unwiredText(unwired.length)} · `}
            To connect: tap a block's dot, then another block's dot · {PARALLEL_HINT}
          </span>
        </div>
      )}

      {modal === "lifemodel" && (
        <LifeModelModal
          initial={nodes.find((n) => n.id === modalNodeId)?.data}
          repairable={repairable}
          crews={!!policies.repair_crews}
          groups={groupNames}
          safety={repairable && !!policies.safety_function}
          capacity={nodes.find((n) => n.id === modalNodeId)?.type === "component"}
          countKind={BLOCK_TYPES[nodes.find((n) => n.id === modalNodeId)?.type]?.count ? nodes.find((n) => n.id === modalNodeId)?.type : null}
          jointBlock={nodes.find((n) => n.id === modalNodeId)?.type === "component"}
          canNeverFail={nodes.find((n) => n.id === modalNodeId)?.type === "component"}
          conditions={conditions}
          nodeId={modalNodeId}
          onClose={() => {
            setModal(null);
            setModalNodeId(null);
          }}
          onSubmit={setNodeModel}
          tree={repairable ? treeRow(treePlan, modalNodeId) : null}
          onTreeLink={pane?.onOpenFull || null}
          onEditPlan={repairable && nodes.find((n) => n.id === modalNodeId)?.type === "component"
            ? (payload) => { const id = modalNodeId; setNodeModel(payload); openPlanFor(id); }
            : null}
        />
      )}
      {modal === "ccf" && ccfCtx && (
        <CcfModal
          initial={ccfCtx}
          memberLabels={(ccfCtx.members || []).map(labelFor)}
          repairable={repairable}
          unit={rbdUnit}
          onClose={() => { setModal(null); setCcfCtx(null); }}
          onSubmit={submitCcf}
        />
      )}
      {modal === "knode" && (
        <KNodeModal
          initial={knodeCtx}
          onClose={() => {
            setModal(null);
            setKnodeCtx(null);
          }}
          onSubmit={submitKnode}
        />
      )}
      {modal === "count" && (
        <CountModal
          initial={countCtx}
          onClose={() => {
            setModal(null);
            setCountCtx(null);
          }}
          onSubmit={submitCount}
        />
      )}
      {modal === "loadshare" && (
        <LoadShareModal
          initial={loadshareCtx}
          onClose={() => { setModal(null); setLoadshareCtx(null); }}
          onSubmit={submitLoadshare}
        />
      )}
      {modal === "standby" && (
        <StandbyModal
          initial={standbyCtx}
          repairable={repairable}
          crews={!!policies.repair_crews}
          onClose={() => {
            setModal(null);
            setStandbyCtx(null);
          }}
          onSubmit={submitStandby}
        />
      )}
      {connectFrom && (
        <ConnectToModal
          from={blockName(nodes.find((n) => n.id === connectFrom) || { id: connectFrom })}
          targets={connectTargets(nodes, edges, connectFrom)}
          onClose={() => setConnectFrom(null)}
          onConnect={(target) => { connectTo(connectFrom, target); setConnectFrom(null); }}
        />
      )}

      {modal === "subsystem" && (
        <SubsystemModal
          exclude={savedRbdId}
          repairable={!!repairable}
          onClose={() => {
            setModal(null);
            setSubsystemNodeId(null);
          }}
          onPick={pickSubsystem}
        />
      )}
      {modal === "costs" && (
        <RbdCostsModal
          initial={diagramCosts}
          unit={rbdUnit}
          onClose={() => setModal(null)}
          onSubmit={(c) => { setDiagramCosts(c); setModal(null); }}
        />
      )}
      {(modal === "crews" || modal === "safety") && (
        <RbdCrewsModal
          section={modal}
          initial={policies}
          groupNames={groupNames}
          repairable={repairable}
          onClose={() => setModal(null)}
          onSubmit={(p) => {
            setPolicies(policyFields(p));
            // A safety function is a repairable diagram's analysis (#298).
            if (p.safety_function) setRepairable(true);
            setModal(null);
          }}
        />
      )}
      {modal === "saverbd" && (
        <RbdSaveModal
          initialName={savedRbdName}
          initialError={saveError}
          onClose={() => setModal(null)}
          onSubmit={onSaveRbd}
        />
      )}
      {modal === "saveasnew" && (
        <RbdSaveModal
          asNew
          initialName={savedRbdName ? `${savedRbdName.replace(SAMPLE_SUFFIX, "")} (copy)` : ""}
          onClose={() => setModal(null)}
          onSubmit={(name) => onSaveRbd(name, true)}
        />
      )}
    </div>
    {phasesOpen && !network && (
      <div className={phasesSide ? "rbd-phases-slot" : undefined}>
        <RbdPhasesPane
          initial={mission.phases}
          nodes={nodes}
          edges={edges}
          unit={rbdUnit}
          conditions={conditions}
          name={(savedRbdName || "").replace(SAMPLE_SUFFIX, "")}
          phone={phone}
          onClose={() => setPhasesOpen(false)}
          onSubmit={(phases) => {
            setMission((m) => {
              const { phases: _p, ...rest } = m;
              return phases ? { ...rest, phases } : rest;
            });
            setPhasesOpen(false);
          }}
        />
      </div>
    )}
    </div>
    {planOpen && repairable && (
      <RbdMaintenancePlan
        nodes={nodes}
        unit={rbdUnit}
        crews={!!policies.repair_crews}
        groupNames={groupNames}
        selected={selectedComponentIds}
        onChange={setPlanNode}
        onShowAll={clearSelection}
        onCrewsAndGroups={() => setModal("crews")}
        onClose={() => togglePlan(false)}
        tree={treePlan}
        onTreeLink={pane?.onOpenFull || null}
        onExpand={expandSubsystems}
      />
    )}
    </div>
    <div
      className="rbd-calc-panel"
      style={{ display: tab === "calc" ? undefined : "none" }}
    >
      {network ? (
        <RbdNetworkPanel
          graph={{ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }}
          active={tab === "calc"}
          name={savedRbdName}
          onNetworkChange={(n) => setMission((m) => ({ ...m, network: n }))}
          onBuild={toBuilder}
        />
      ) : (
      <RbdCalculator
        graph={{ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }}
        validation={validation}
        stale={validationStale}
        onValidate={runValidate}
        rbdId={savedRbdId}
        name={savedRbdName}
        onBuild={toBuilder}
        onOpenBlock={openBlockModel}
        onFixVote={savedRbdReadOnly ? null : fixVote}
        onProduction={setProduction}
        onCurrentState={setAsOfState}
        onNodeData={(updates) =>
          // #52: covariate schedules set in the calculator, put on their blocks (unsaved); and the
          // values of covariates left open at the blocks' positions (null takes one off).
          setNodes((nds) => nds.map((n) => (updates[n.id] ? { ...n, data: applyBlockExtras(n.data, updates[n.id]) } : n)))
        }
        onConditions={setConditions}
        onTime={setCalcTime}
      />
      )}
      <RbdPhasesResult
        graph={{ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }}
        active={tab === "calc"}
        name={savedRbdName}
        onEdit={savedRbdReadOnly ? null : () => { setTab("builder"); setPhasesOpen(true); }}
        currentState={asOfState}
      />
      <RbdRepairAvailability
        graph={{ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }}
        rbdId={savedRbdId}
        active={tab === "calc"}
        onNodeData={savedRbdReadOnly ? null : (updates) =>
          setNodes((nds) => nds.map((n) => (updates[n.id] ? { ...n, data: applyBlockExtras(n.data, updates[n.id]) } : n)))}
      />
    </div>
    <div
      className="rbd-calc-panel"
      style={{ display: tab === "tree" ? undefined : "none" }}
    >
      {network ? <NetworkOnlyNote what="A fault tree" onCalc={() => setTab("calc")} /> : (
      <RbdFaultTree
        graph={{ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }}
        validation={validation}
        stale={validationStale}
        active={tab === "tree"}
        name={savedRbdName}
        onBuild={toBuilder}
        calcTime={calcTime}
      />
      )}
    </div>
    <div
      className="rbd-calc-panel"
      style={{ display: tab === "design" ? undefined : "none" }}
    >
      {network ? <NetworkOnlyNote what="Redundancy design" onCalc={() => setTab("calc")} /> : (
      <RbdDesignPanel
        graph={{ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }}
        onApply={applyDesign}
        onBuild={toBuilder}
        readOnly={savedRbdReadOnly}
        onSaveCopy={savedRbdId ? () => saveFromTab("saveasnew") : null}
        onView={() => {
          setTab("builder");
          // Once the canvas is shown again (it can't be fitted while hidden).
          window.setTimeout(() => fitView(fitOptionsFor(wrapper.current?.clientWidth || window.innerWidth, embedded)), 60);
        }}
      />
      )}
    </div>
    <div
      className="rbd-calc-panel"
      style={{ display: tab === "targets" ? undefined : "none" }}
    >
      {network ? <NetworkOnlyNote what="Target allocation" onCalc={() => setTab("calc")} /> : (
      <RbdTargets
        graph={{ nodes: calcNodes, edges, unit: rbdUnit, repairable, ccf_groups: ccfGroups, ...costsField }}
        onBuild={toBuilder}
      />
      )}
    </div>
    {tab === "outages" && (
      <div className="rbd-calc-panel">
        <Suspense fallback={<Loading />}>
          <OutageHistory
            rbdId={savedRbdId}
            graph={{ nodes, edges, unit: rbdUnit }}
            readOnly={savedRbdReadOnly}
            onBuild={toBuilder}
            onSave={quickSave}
            onSaveCopy={savedRbdId ? () => saveFromTab("saveasnew") : null}
            onApplyModels={(updates) =>
              // Models fitted from the log, put on their blocks (unsaved).
              setNodes((nds) => nds.map((n) => (updates[n.id] ? { ...n, data: { ...n.data, ...updates[n.id] } } : n)))
            }
          />
        </Suspense>
      </div>
    )}
    </div>
    </div>
    </RbdVoteFixContext.Provider>
    </RbdRenameContext.Provider>
    </RbdCcfContext.Provider>
    </RbdRepairableContext.Provider>
    </RbdCountedContext.Provider>
    </RbdUnitContext.Provider>
  );
}


// The RBD editor: the builder's tabs (Builder, Calculator, Fault tree, Design, Targets, Outage
// history) for the diagram `rbdId` (none: a new one, or `imported`, unsaved). The RBD page
// (views/RbdBuilder.jsx) and the Explorer's table area (RbdPane.jsx) both show this one
// component, so a change here is a change to both (Derryn, 9 Nov 2026).
//
//   embedded   in the Explorer's table area: it fills the pane, takes keys only from inside
//              itself, shows the diagram's name and whether it's saved in its toolbar, and leaves
//              the address's ?tab= alone
//   onSaved(id)      saved (a new id after Save as new, or a first save)
//   onMeta({id, name, readOnly})   onTab(tab)   onDirty(changed since opened or saved)
//   onDraft(graph)   an unsaved diagram's canvas as it changes (the page keeps it over a reload)
//   onLoadError(err) the diagram couldn't be opened (not there, not yours, offline)
//   addModel, onModelAdded   a model's "Add to an RBD" (#294), on the page
// Why a block is greyed on a repairable diagram, and what to use instead.
// Load-sharing alone: the calculation package repairs a load-sharing group only as one unit.
const REPAIRABLE_GREYED = "Not on repairable diagrams yet: its units can't yet be repaired one by one while the others "
  + "carry the load. Draw each unit as a component, or use a non-repairable diagram";

// Connect to › Another block… (more blocks than fit in the menu): the block
// to draw a line to, picked from a searchable list.
function ConnectToModal({ from, targets, onClose, onConnect }) {
  const [target, setTarget] = useState("");
  return (
    <FormModal title={`Connect ${from} to`} submitLabel="Connect" canSubmit={!!target}
               missing={target ? null : "Choose the block to connect to."}
               onClose={onClose} onSubmit={() => { onConnect(target); }}>
      <Field label="Block">
        <Select options={targets.map((t) => ({ value: t.id, label: t.label }))} value={target} onChange={setTarget}
                placeholder="Choose a block" searchable autoFocus />
      </Field>
    </FormModal>
  );
}

// How to connect blocks, in words (the hint under the canvas names the same ways).
const WIRING_HINT = "To connect it, drag from its dot to another block's dot, select two blocks and press C, or right-click it › Connect to.";
// How to put blocks side by side (#898): said after a block lands in series, and under the canvas.
const BESIDE_HINT = "For a block beside it instead, select it and choose + Add block › New block beside it.";
const PARALLEL_HINT = "Side by side: select a block, then + Add block › New block beside it; select several, then + Add block › Voting node";
const unwiredText = (n) => `${n} block${n === 1 ? " isn't" : "s aren't"} connected`;

export default function RbdEditor({ embedded = false, ...props }) {
  return (
    <div className={"rbd-wrap" + (embedded ? " rbd-wrap-embedded" : "")}>
      <ReactFlowProvider>
        <Builder embedded={embedded} {...props} />
      </ReactFlowProvider>
    </div>
  );
}
