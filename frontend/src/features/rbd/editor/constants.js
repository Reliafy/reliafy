// The RBD editor's fixed values: its time units, the starting canvas, how lines are drawn, how
// the view is fitted, and the words its hints share.
import { MarkerType } from "reactflow";

export const TIME_UNITS = [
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
export const TYPE_PREFIX = {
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
export const HORIZONTAL = { sourcePosition: "right", targetPosition: "left" };

export const COL_GAP = 280;
export const ROW_GAP = 150;

export const INITIAL_NODES = [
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

export const EDGE_OPTIONS = {
  type: "smoothstep",
  markerEnd: { type: MarkerType.ArrowClosed, width: 18, height: 18 },
};

// Fitting the view fills the canvas's width (block text is sized to read at
// about 0.55), never zooms a small diagram past 0.75 (where block text is the
// page's size), and never zooms out so far that the text is unreadable: past
// that a large diagram is a pan away.
export const FIT_OPTIONS = { padding: 0.02, minZoom: 0.45, maxZoom: 0.75, duration: 300 };
// On a phone the whole diagram fits on load, however small that makes it: a
// diagram cut off at both edges looks broken, and a pinch zooms in. The same
// in a pane beside the tree (``whole``), which is narrow at any screen width.
export const PHONE_CANVAS = 600;
export function fitOptionsFor(width, whole = false) {
  return whole || (width && width <= PHONE_CANVAS) ? { ...FIT_OPTIONS, minZoom: 0.2 } : FIT_OPTIONS;
}
// The sized canvas (see sizeCanvas): its least height (the unsized canvas's
// own) and the frame below it (the page's bottom padding).
export const CANVAS_MIN = 440;
// The Common-cause group button's "?": what it does, and that nothing changes until a group is made.
export const CCF_TIP = "Optional. Couples the selected redundant blocks by a shared cause, so they can fail together "
  + "(the β-factor model). Nothing changes until you make a group. The Common-cause groups guide has the detail.";
export const FRAME_BOTTOM = 20;

// A repairable diagram's crews, groups and safety settings (#156, #157): the
// graph keys that are set.
export const POLICY_KEYS = ["repair_crews", "maintenance_groups", "safety_function", "target_sil"];
export function policyFields(policies) {
  const out = {};
  for (const k of POLICY_KEYS) if (policies?.[k]) out[k] = policies[k];
  return out;
}

// How many repairs can run at once, shared by every block; 0 when nothing limits them.
export const crewLimit = (policies) => Number(policies?.repair_crews?.crews ?? policies?.repair_crews) || 0;

// Shared samples are stored with a "(sample)" suffix; the header says so with a chip.
export const SAMPLE_SUFFIX = /\s*\(sample\)\s*$/i;

// Why a block is greyed on a repairable diagram, and what to use instead.
// Load-sharing alone: the calculation package repairs a load-sharing group only as one unit.
export const REPAIRABLE_GREYED = "Not on repairable diagrams yet: its units can't yet be repaired one by one while the others "
  + "carry the load. Draw each unit as a component, or use a non-repairable diagram";

// How to connect blocks, in words (the hint under the canvas names the same ways).
export const WIRING_HINT = "To connect it, drag from its dot to another block's dot, select two blocks and press C, or right-click it › Connect to.";
// How to put blocks side by side (#898): said after a block lands in series, and under the canvas.
export const BESIDE_HINT = "For one beside it instead: + Add block › New block beside it.";
export const PARALLEL_HINT = "Side by side: select a block, then + Add block › New block beside it; select several, then + Add block › Voting node";
export const unwiredText = (n) => `${n} block${n === 1 ? " isn't" : "s aren't"} connected`;
