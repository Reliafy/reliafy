// What was typed on an RBD's Design and Targets tabs (prices, most copies, goal, target, mission
// time, weights), kept with the diagram as graph.tab_settings {design, targets}: it was all gone
// after a save and a reload (SYS-DSN-01, SYS-ALC-01). It changes no result, so it isn't part of what
// makes one out of date, nor a step for Undo. Tested in tabSettings.test.js.
const freeze = (o) => Object.freeze(Object.fromEntries(Object.entries(o).map(([k, v]) => [k, v && typeof v === "object" ? Object.freeze(v) : v])));

export const TAB_DEFAULTS = Object.freeze({
  design: freeze({
    t: "",
    goal: "budget", // budget | target
    budget: { cost: "", weight: "", volume: "" },
    target: "99",
    weight: false, // a weight limit and column
    volume: false,
    mixing: true,
    blocks: {}, // {nodeId: its row}
  }),
  targets: freeze({
    t: "",
    method: null, // null: the first of the diagram's kind
    apportion: "cost_based",
    levers: "both",
    target: null, // null: 99, or 99.9 for an availability
    blocks: {}, // {nodeId: {fixed, weight, max, …}}
  }),
});

const isMap = (v) => !!v && typeof v === "object" && !Array.isArray(v);

// A tab's settings to show: what the diagram keeps (``kept``, the whole of tab_settings) over the defaults.
export function tabSettings(kept, tab) {
  const saved = isMap(kept?.[tab]) ? kept[tab] : {};
  return Object.fromEntries(Object.entries(TAB_DEFAULTS[tab]).map(([k, d]) =>
    [k, saved[k] === undefined ? d : isMap(d) ? { ...d, ...saved[k] } : saved[k]]));
}

// ``kept`` with ``patch`` made to a tab: only what differs from the defaults, and only the rows of
// blocks still in the diagram (``ids``). null when nothing does.
export function keepTab(kept, tab, patch, ids = null) {
  const next = { ...tabSettings(kept, tab), ...patch };
  if (ids) next.blocks = Object.fromEntries(Object.entries(next.blocks).filter(([id]) => ids.has(id)));
  const changed = Object.entries(next).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(TAB_DEFAULTS[tab][k]));
  const { [tab]: _was, ...others } = kept || {};
  const out = changed.length ? { ...others, [tab]: Object.fromEntries(changed) } : others;
  return Object.keys(out).length ? out : null;
}

// How many decimals show a reliability without rounding it up to a target it misses: 0.979977 against
// 0.98 needs five, where four read 0.9800.
export function decimalsBelow(value, target, least = 4, most = 9) {
  if (!(value < target)) return least;
  for (let d = least; d < most; d += 1) if (Math.round(value * 10 ** d) / 10 ** d < target) return d;
  return most;
}
