// The Explorer's LSA tab (Assets › Explorer, ?tab=lsa; ?tab=packages, its name
// until 9 Nov 2026, opens it too): the logistic support analysis of the tasks
// at the picked position or location and inside it. The RCM says what is done
// and why; the LSA says how: per task the labour, tools and instruments,
// spares, consumables, access and method, and the work packages that bundle
// tasks done on one visit (each visit raises one work order). The logic here;
// the page is components/LsaPanel.jsx, a task's LSA components/LsaTask.jsx (the Products LSA tab) and components/TaskNeeds.jsx (the Explorer task panel's What it needs section).

import { partUnit } from "./partUnits.js";
import { sheetCsv } from "./csv.js";
import { exactCost, formatCost } from "./money.js";
import { OUTCOME_LABEL, triggerText } from "./rcmWorksheet.js";
import { formatDecimals } from "./format.js";
import { lateBy, lateVisit } from "./visitLate.js";
import { taskEveryText } from "./taskEvery.js";
import { costLeftOut } from "./taskCosts.js";

const DAY = 86400000;
const toDay = (s) => Date.parse(`${String(s).slice(0, 10)}T00:00:00Z`);

// What a read is limited to for a row: a position, or a place.
export function packageScope(row) {
  if (row?.type === "pos") return { position_id: row.key };
  if (row?.type === "loc") return { location_id: row.key };
  return null;
}

// "Every Saturday", "The first Saturday of every month", "Every 4 weeks, counted from the day it was done".
export function cadenceWords(pkg) {
  const text = pkg?.cadence?.text || pkg?.cadence_text || "";
  return text ? text[0].toUpperCase() + text.slice(1) : "";
}

export function ordinal(n) {
  const k = Number(n);
  const tail = k % 100 >= 11 && k % 100 <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" }[k % 10] || "th");
  return `${k}${tail}`;
}

// Which visits an "every Nth visit" task goes on: it counts from the first visit, so every 3rd is
// visits 1, 4, 7 (backend: (visit - 1) % N == 0). "Visits 1, 4, 7 and so on", or "" for no N.
export function nthVisitsText(n) {
  const k = Number(n);
  if (!Number.isInteger(k) || k < 2) return "";
  return `Visits ${[1, 1 + k, 1 + 2 * k].join(", ")} and so on: the first visit, then every ${ordinal(k)}.`;
}

// A member's visit rule in words: "every visit", "every 4th visit (1, 5, 9…)".
export function visitRuleText(member) {
  const k = Number(member?.every_nth);
  if (member?.visit_rule === "nth" && Number.isInteger(k) && k >= 2) return `every ${ordinal(k)} visit (${1}, ${1 + k}, ${1 + 2 * k}…)`;
  return "every visit";
}

// How late a top package is, in days past its tolerance (0: on time). Its open
// work order says (frozen while paused), or the visit still to do with none raised
// for it. With work orders off neither is there: a next visit past its tolerance counts.
export function daysLate(pkg, today) {
  const visit = pkg?.open_work_order || pkg?.owed_visit;
  if (visit) return visit.late ? Math.max(1, visit.days_late || 0) : 0;
  if (!pkg?.next_visit || !today || pkg.pause) return 0;
  // A window in hours is counted on the meter, not in days.
  if (pkg.tolerance?.unit === "hours") return 0;
  const tol = pkg.tolerance?.enforced ? pkg.tolerance.amount || 0 : 0;
  // A visit that moved is on time to its new day, or to the end of its own window when that's later.
  const until = Math.max(toDay(pkg.next_visit) + (pkg.visit ? 0 : tol * DAY), pkg.visit ? toDay(pkg.visit.original_due) + tol * DAY : 0);
  const over = Math.round((toDay(today) - until) / DAY);
  return over > 0 ? over : 0;
}

// "3 days late", "10 h late" where its hour meter decides it, "" (on time).
export function lateText(pkg, today) {
  const by = lateBy(lateVisit(pkg), daysLate(pkg, today));
  return by && `${by} late`;
}

// The Package the tasks… table: each draft a row, ticked, with the name it'll
// get; layers know their top.
export function proposalRows(drafts = []) {
  return drafts.map((d) => ({
    ref: d.ref, name: d.name, ticked: true, layerOf: d.layer_of || null, draft: d,
  }));
}

// Tick or untick one row: unticking a top unticks its layers (they visit on
// its visits); ticking a layer ticks its top.
export function toggleRow(rows, ref, on) {
  const row = rows.find((r) => r.ref === ref);
  if (!row) return rows;
  return rows.map((r) => {
    if (r.ref === ref) return { ...r, ticked: on };
    if (!on && r.layerOf === ref) return { ...r, ticked: false };
    if (on && row.layerOf && r.ref === row.layerOf) return { ...r, ticked: true };
    return r;
  });
}

export function renameRow(rows, ref, name) {
  return rows.map((r) => (r.ref === ref ? { ...r, name } : r));
}

// The ticked rows as the batch to make: tops (with the tolerance in days)
// before their layers.
export function proposalBatch(rows, { tolerance = null } = {}) {
  const ticked = rows.filter((r) => r.ticked);
  const tol = tolerance === "" || tolerance == null ? null : Number(tolerance);
  return ticked.map((r) => ({
    ref: r.ref, ...r.draft.create, name: r.name.trim() || r.draft.name,
    ...(!r.layerOf && tol != null && Number.isFinite(tol) && tol > 0 ? { tolerance: Math.round(tol), tolerance_unit: "days" } : {}),
  }));
}

// What's wrong with the table before making it (null: nothing).
export function proposalProblem(rows) {
  const ticked = rows.filter((r) => r.ticked);
  if (!ticked.length) return "Tick at least one package to make.";
  if (ticked.some((r) => !r.name.trim())) return "Give every ticked package a name.";
  return null;
}

// The tasks that could join a package: those in a proposal's drafts (in no package, not an item's
// or a round), A–Z. `pkg`: only its kind, by operating hours or by the calendar (never both in one).
export function freeTasks(proposal, pkg = null) {
  const seen = new Map();
  const fits = (t) => !pkg || (t.unit === "hours") === (pkg.cadence?.unit === "hours");
  for (const d of proposal?.drafts || []) for (const t of d.tasks || []) if (!seen.has(t.id) && fits(t)) seen.set(t.id, t);
  return [...seen.values()].sort((a, b) => a.name.localeCompare(b.name, "en", { sensitivity: "base", numeric: true }));
}

// The Summary's "Next visit": the soonest visit of a package any of the
// position's tasks is in, or null.
export function nextVisit(tasks = []) {
  let best = null;
  for (const t of tasks) {
    if (t.due_by !== "package" || !t.package || !t.next_due) continue;
    if (!best || t.next_due < best.on) best = { name: t.package.name, id: t.package.id, on: t.next_due };
  }
  return best;
}

export const WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];
// What a new package starts with (both shown, and changed, in its dialog):
// visits on a Monday, on time up to 1 day after the visit date.
export const DEFAULT_VISIT_DAY = "monday";
export const DEFAULT_TOLERANCE_DAYS = 1;
export const dayName = (d) => d[0].toUpperCase() + d.slice(1);

// ---- the tab's table of tasks --------------------------------------------------------
// The LSA tab is a table of every task on the picked row and below it (the
// server's task-table read), formatted like the RCM table: search it, sort it,
// tick tasks and package them together, with what each needs beside it.


export const TASK_COLUMNS = [
  { id: "position", label: "Position", width: 170, title: "The position or place the task is on" },
  { id: "mode", label: "Failure mode", width: 230, title: "The failure mode it prevents, with its function › functional failure" },
  { id: "task", label: "Task", width: 240 },
  { id: "from", label: "From", width: 200, title: "Where the task came from: an RCM decision (the failure modes it serves) or added directly (and why)" },
  { id: "kind", label: "Kind", width: 140, title: "On condition, fixed interval or failure finding" },
  { id: "interval", label: "Interval", width: 130 },
  { id: "trade", label: "Trade", width: 110 },
  { id: "due", label: "Next due", width: 110 },
  { id: "package", label: "Package", width: 200, title: "The work package it's done in; blank when it's done on its own" },
  { id: "cost", label: "Cost each time", width: 130, num: true, title: "What the task costs each time it's done: typed on the task, or from its LSA (labour at trade rates, spares, consumables)" },
  { id: "hours", label: "Labour", width: 150, title: "Hours by trade: each line's people × hours (hover for the lines)" },
  { id: "people", label: "People", width: 74, num: true, title: "How many people the work needs" },
  { id: "tools", label: "Tools", width: 170, title: "Tools and instruments (hover for the full list)" },
  { id: "spares", label: "Spares", width: 170, title: "Spare parts to bring (hover for the full list)" },
  { id: "consumables", label: "Consumables", width: 170, title: "Consumables to bring (hover for the full list)" },
  { id: "method", label: "Method", width: 180, title: "How it's done" },
];
export const DEFAULT_TASK_COLUMNS = TASK_COLUMNS.map((c) => c.id);
// The Maintenance tab (Derryn, 12 Nov 2026: "all maintenance tasks", from RCM or added
// directly, with their costs) is the same table with the planning columns first; the
// LSA's needs (labour, tools, spares…) stay in its chooser.
export const MAINTENANCE_COLUMNS = ["position", "task", "from", "interval", "cost", "due", "package", "kind"];
// The Maintenance tab draws its columns in that order (the cost beside the interval, in view
// without scrolling); any other column chosen follows, in the table's own order.
export function maintenanceOrder(columns) {
  const rank = (id) => { const i = MAINTENANCE_COLUMNS.indexOf(id); return i < 0 ? MAINTENANCE_COLUMNS.length : i; };
  return columns.map((c, i) => [c, i]).sort((a, b) => rank(a[0].id) - rank(b[0].id) || a[1] - b[1]).map(([c]) => c);
}
// A product's design (its maintenance programme) has no due dates and no
// packages: its tasks fall due and are packaged into visits on the items built
// from it. Its LSA table leaves those columns out.
const DESIGN_HIDDEN = new Set(["due", "package"]);
// workManagement false (workManagement.js): a hypothetical plan, so Next due reads Next planned.
export function lsaColumns({ design = false, workManagement = true } = {}) {
  const cols = design ? TASK_COLUMNS.filter((c) => !DESIGN_HIDDEN.has(c.id)) : TASK_COLUMNS;
  return workManagement ? cols : cols.map((c) => (c.id === "due" ? { ...c, label: "Next planned" } : c));
}
const COLUMN_IDS = new Set(DEFAULT_TASK_COLUMNS);
const COUNTED = { tools: "tools", spares: "spares", consumables: "consumables" };

// What each column shows for a task (and what it sorts and searches by).
export function kindText(t) {
  // A failure mode's response (responses.py): "Corrective: on failure", "Follow-on: when found".
  if (t.trigger?.kind === "failure") return "Corrective: on failure";
  if (t.trigger?.kind === "found") return "Follow-on: when found";
  if (t.on_event) return triggerText(t.trigger) || "on event";
  return OUTCOME_LABEL[t.kind] || "";
}
export function modeLine(m) {
  return m ? [m.function, m.failure].filter(Boolean).join(" › ") : "";
}
// Who does a task: its own trade or, with none typed on it, the trades its labour names.
export function tradeText(t) {
  if (t?.trade) return t.trade;
  const seen = new Map();
  for (const x of t?.resources?.labour || []) if (x.trade && !seen.has(x.trade.toLowerCase())) seen.set(x.trade.toLowerCase(), x.trade);
  return [...seen.values()].join(", ");
}

export function cellText(t, col) {
  switch (col) {
    case "position": return t.subject?.name || "";
    case "mode": return t.modes?.[0]?.text || "";
    case "task": return t.name || "";
    case "kind": return kindText(t);
    case "interval": return t.on_event ? "" : taskEveryText(t);
    case "trade": return tradeText(t);
    case "due": return t.next_due || "";
    case "package": return t.package?.name || "";
    case "from": return fromText(t);
    case "cost": return t.cost?.amount != null ? money(t.cost.amount) : "";
    case "hours": return t.resources?.labour_hours ? labourText(t) : "";
    case "people": return t.resources?.people ? String(t.resources.people) : "";
    case "tools": case "spares": case "consumables":
      return shortList((t.resources?.[COUNTED[col]] || []).map((x) => x.name || x.part_number));
    case "method": return t.resources?.method || "";
    default: return "";
  }
}

// Where a task came from, in words: "RCM: Seal leaks +1" (the failure modes it serves) for a
// decision's task; "Added directly: law, regulation or standard (AS 1851)" for one added by
// hand, which may serve failure modes too ("… · prevents Seal leaks").
export const SOURCE_WORDS = {
  manual: "own practice", oem: "maker's recommendation", statutory: "law, regulation or standard", other: "other",
};
export function fromRcm(t) {
  return !t.source || t.source === "rcm";
}
export function fromText(t) {
  // A response names the failure mode it answers.
  const resp = ["failure", "found"].includes(t.trigger?.kind) ? t.trigger.failure_mode?.text : null;
  if (resp) return `Failure mode: ${resp}`;
  const modes = (t.modes || []).map((m) => m.text).filter(Boolean);
  const listed = modes.length ? `${modes[0]}${modes.length > 1 ? ` +${modes.length - 1}` : ""}` : "";
  if (fromRcm(t)) return listed ? `RCM: ${listed}` : "RCM";
  const why = SOURCE_WORDS[t.source] || "";
  const head = `Added directly${why ? `: ${why}` : ""}${t.reference ? ` (${t.reference})` : ""}`;
  return listed ? `${head} · prevents ${listed}` : head;
}

// Money as people read it, in the workspace's currency, to the cent: "$1,250", "$142.50", "$12,345".
export function money(v) {
  return Number.isFinite(v) ? exactCost(v) : "";
}

// Where a task's cost came from, in words, and what's missing from it.
//   typed: "Typed on the task."; lsa: "From its LSA: labour $270, spares and consumables $124.50."
//   (and "Not counted: 1 h Electrician (no rate), Gasket (no price)." when part of it couldn't be
//   priced); none: "Not set yet: …".
export function costWhere(cost) {
  if (!cost || cost.amount == null) {
    const missing = cost?.lsa?.missing_rates?.length ? ` Its labour needs a rate for ${cost.lsa.missing_rates.join(", ")}.` : "";
    return `Not set yet: type what it costs each time, or price its LSA.${missing}`;
  }
  if (cost.source === "typed") return "Typed on the task.";
  // A scheduled replacement whose LSA prices no parts: what a planned replacement costs in its class.
  if (cost.source === "class") return `A planned replacement in its class${cost.class ? `, ${cost.class}` : ""} (its LSA prices no parts). Type a cost to change it.`;
  const l = cost.lsa || {};
  const parts = [
    l.labour_cost != null && `labour ${money(l.labour_cost)}`,
    l.materials_cost != null && `spares and consumables ${money(l.materials_cost)}`,
  ].filter(Boolean);
  const out = costLeftOut(cost);
  return `From its LSA: ${parts.join(", ")}.${out.length ? ` Not counted: ${out.join(", ")}.` : ""}`;
}

// The Maintenance tab's foot: what the tasks shown cost each time, together, and how many have
// no cost yet ("$1,240 each time for 5 tasks; 2 have no cost yet").
export function costFoot(tasks = []) {
  const priced = tasks.filter((t) => t.cost?.amount != null);
  const none = tasks.length - priced.length;
  const sum = priced.reduce((n, t) => n + t.cost.amount, 0);
  const head = priced.length ? `${money(sum)} each time for ${priced.length === tasks.length ? "them all" : `the ${priced.length} with a cost`}` : "No costs yet";
  return none && priced.length ? `${head}; ${none} ${none === 1 ? "has" : "have"} no cost yet.` : `${head}.`;
}

// The Maintenance tab shows the row's own tasks unless "Include what's inside" is on.
export function tasksHere(tasks, key, below = false) {
  return below ? tasks : tasks.filter((t) => t.subject?.id === key);
}

// The first names and how many more: "Torque wrench, Multimeter +1".
export function shortList(names, show = 2) {
  const list = names.filter(Boolean);
  const more = list.length - show;
  return list.slice(0, show).join(", ") + (more > 0 ? ` +${more}` : "");
}

// A task's labour by trade (a line with no trade takes the task's), each
// trade's people × hours added up: "Fitter 2 h, Electrician 1 h +1"; "1.5 h"
// when no trade is set.
export function labourText(t) {
  const by = new Map();
  for (const x of t.resources?.labour || []) {
    const trade = x.trade || t.trade || "";
    const row = by.get(trade.toLowerCase()) || { trade, hours: 0 };
    row.hours += (x.people || 1) * (x.hours || 0);
    by.set(trade.toLowerCase(), row);
  }
  if (!by.size) return t.resources?.labour_hours ? `${num(t.resources.labour_hours)} h` : "";
  return shortList([...by.values()].map((x) => `${x.trade ? `${x.trade} ` : ""}${num(x.hours)} h`));
}

// A number as people read it: up to 2 decimals, no trailing zeros.
export function num(v) {
  return Number.isFinite(v) ? String(Math.round(v * 100) / 100) : "";
}

// A resource line in words: "2 × O-ring", "0.2 kg Grease", "Photometer (reads Free chlorine)".
export function lineText(kind, x) {
  if (kind === "labour") return `${x.people || 1} × ${x.trade || "anyone"} for ${num(x.hours)} h`;
  if (kind === "tools") return `${x.qty ? `${num(x.qty)} × ` : ""}${x.name}${x.point ? ` (reads ${x.point.name})` : ""}`;
  if (kind === "spares") return `${num(x.qty)} × ${partLabel(x)}`;
  if (kind === "consumables") return `${num(x.qty)}${x.unit ? ` ${partUnit(x.qty, x.unit)}` : ""} ${x.name}`;
  return "";
}

// The full list behind a column of names, for its hover: one line each.
export function countTitle(t, col) {
  if (col === "hours") return (t.resources?.labour || []).map((x) => lineText("labour", { ...x, trade: x.trade || t.trade })).join("\n");
  const kind = COUNTED[col];
  return kind ? (t.resources?.[kind] || []).map((x) => lineText(kind, x)).join("\n") : "";
}

const DAYS = { hours: 1 / 24, days: 1, weeks: 7, months: 30.4375, years: 365.25 };
// The value a column sorts by: an interval by its length in days, the rest by text.
function sortValue(t, col) {
  if (col === "interval") return t.on_event || t.interval == null ? null : t.interval * (DAYS[t.unit] ?? 1);
  if (col === "hours") return t.resources?.labour_hours || null;
  if (col === "people") return t.resources?.people || null;
  if (col === "cost") return t.cost?.amount ?? null;
  const v = cellText(t, col);
  return v === "" ? null : v.toLowerCase();
}

// Every word of the search somewhere in the row's columns (and the second line
// of its failure mode, and its other failure modes).
export function searchTasks(tasks, q) {
  const words = String(q || "").toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return tasks;
  return tasks.filter((t) => {
    const hay = [...DEFAULT_TASK_COLUMNS.map((c) => cellText(t, c)), ...(t.modes || []).flatMap((m) => [m.text, modeLine(m)])]
      .join(" ").toLowerCase();
    return words.every((w) => hay.includes(w));
  });
}

// ?sort=due,-interval: the keys in order, "-" for descending.
export function parseSort(param) {
  return String(param || "").split(",").map((s) => s.trim()).filter(Boolean)
    .map((s) => (s.startsWith("-") ? { col: s.slice(1), dir: -1 } : { col: s, dir: 1 }))
    .filter((k) => COLUMN_IDS.has(k.col)).slice(0, 3);
}
export function sortParam(keys) {
  return keys.map((k) => (k.dir < 0 ? `-${k.col}` : k.col)).join(",");
}

// A header clicked: the only key (again: the other way round, then off).
// Shift-clicked: added as the next key (again: the other way round, then off).
export function nextSort(keys, col, shift = false) {
  const at = keys.findIndex((k) => k.col === col);
  if (!shift) {
    if (at === 0 && keys.length === 1) return keys[0].dir === 1 ? [{ col, dir: -1 }] : [];
    return [{ col, dir: 1 }];
  }
  if (at < 0) return [...keys, { col, dir: 1 }].slice(0, 3);
  if (keys[at].dir === 1) return keys.map((k, i) => (i === at ? { col, dir: -1 } : k));
  return keys.filter((_, i) => i !== at);
}

// Blank values last whichever way; then position and task A–Z.
export function sortTasks(tasks, keys) {
  const cmpKey = (a, b, { col, dir }) => {
    const x = sortValue(a, col), y = sortValue(b, col);
    if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1;
    const c = typeof x === "number" ? x - y : x.localeCompare(y, "en", { numeric: true });
    return c * dir;
  };
  const tail = [{ col: "position", dir: 1 }, { col: "task", dir: 1 }];
  return [...tasks].sort((a, b) => {
    for (const k of [...keys, ...tail]) {
      const c = cmpKey(a, b, k);
      if (c) return c;
    }
    return a.id < b.id ? -1 : a.id > b.id ? 1 : 0;
  });
}

// The tick box for every task shown: all, some or none ticked.
export function tickState(shown, picked) {
  const n = shown.filter((t) => picked.has(t.id)).length;
  return n === 0 ? "none" : n === shown.length ? "all" : "some";
}
export function tickAll(shown, picked, on) {
  const next = new Set(picked);
  for (const t of shown) if (on) next.add(t.id); else next.delete(t.id);
  return next;
}

// A new package's cadence from the tasks picked: the commonest calendar
// interval among them (weekly → every week on the weekday; monthly and longer
// → the first weekday of every N months), and a note when they differ.
export function cadenceFor(tasks) {
  const count = new Map();
  for (const t of tasks) {
    if (t.on_event || t.interval == null || !(t.unit in DAYS) || t.unit === "hours") continue;
    const key = `${t.interval} ${t.unit}`;
    count.set(key, (count.get(key) || 0) + 1);
  }
  if (!count.size) return { every: 1, unit: "weeks", mixed: false };
  const [best] = [...count].sort((a, b) => b[1] - a[1] || DAYS[a[0].split(" ")[1]] * Number(a[0].split(" ")[0]) - DAYS[b[0].split(" ")[1]] * Number(b[0].split(" ")[0]));
  let [every, unit] = best[0].split(" ");
  every = Number(every);
  if (unit === "days" && every % 7 === 0) { every /= 7; unit = "weeks"; }
  if (unit === "years") { every *= 12; unit = "months"; }
  if (!Number.isInteger(every) || every < 1) { every = Math.max(1, Math.round(every)); }
  return { every, unit, mixed: count.size > 1 };
}

// A package by operating hours from tasks by hours: visits at the shortest interval, and each
// task whose interval is a whole multiple of it on every Nth visit (a 100 h task on every
// second 50 h service). null when the tasks aren't all by hours.
export function hoursCadenceFor(tasks) {
  if (!tasks.length || !tasks.every((t) => t.unit === "hours" && Number(t.interval) > 0)) return null;
  const every = Math.max(1, Math.round(Math.min(...tasks.map((t) => Number(t.interval)))));
  const members = tasks.map((t) => {
    const k = Number(t.interval) / every;
    return Number.isInteger(k) && k >= 2 && k <= 100 ? { task_id: t.id, visit_rule: "nth", every_nth: k } : t.id;
  });
  return { every, unit: "hours", members, mixed: tasks.some((t) => Number(t.interval) % every !== 0) };
}

// A task's interval in a package's unit, when it converts exactly (a year is 12 months, a week 7
// days); null when it doesn't (months against weeks).
function intervalIn(t, unit) {
  const n = Number(t.interval);
  if (!(n > 0) || t.on_event) return null;
  if (t.unit === unit) return n;
  if (t.unit === "years" && unit === "months") return n * 12;
  if (t.unit === "weeks" && unit === "days") return n * 7;
  if (t.unit === "days" && unit === "weeks" && n % 7 === 0) return n / 7;
  return null;
}

// Each task's visits in a new package going every `every` `unit`: a task at a whole multiple of
// it on every Nth visit (a 100 h oil change on every second 50 h service; a yearly check on every
// 4th quarterly visit), the rest on every visit. A task id, or {task_id, visit_rule, every_nth}.
export function packageMembers(tasks, every, unit) {
  const e = Number(every);
  return tasks.map((t) => {
    const n = intervalIn(t, unit);
    const k = n != null && e > 0 ? n / e : null;
    return k != null && Number.isInteger(k) && k >= 2 && k <= 100 ? { task_id: t.id, visit_rule: "nth", every_nth: k } : t.id;
  });
}

// The visits in words, when the tasks' intervals differ: "On every visit: A, B. On every 2nd
// visit: C." Empty when every task goes on every visit.
export function visitPlanText(tasks, every, unit) {
  const members = packageMembers(tasks, every, unit);
  if (!members.some((m) => typeof m === "object")) return "";
  const by = new Map();
  members.forEach((m, i) => {
    const k = typeof m === "object" ? m.every_nth : 1;
    if (!by.has(k)) by.set(k, []);
    by.get(k).push(tasks[i].name);
  });
  return [...by].sort((a, b) => a[0] - b[0])
    .map(([k, names]) => `On every ${k === 1 ? "" : `${ordinal(k)} `}visit: ${names.join(", ")}.`).join(" ");
}

// The tasks' intervals, when they differ: "50 h (2 tasks), 100 h (1 task)".
export function intervalsText(tasks) {
  const count = new Map();
  for (const t of tasks) {
    const key = t.on_event ? "on an event" : t.interval != null ? `${t.interval} ${t.unit === "hours" ? "h" : t.unit}` : "no interval";
    count.set(key, (count.get(key) || 0) + 1);
  }
  if (count.size < 2) return "";
  return [...count].map(([k, n]) => `${k} (${n} task${n === 1 ? "" : "s"})`).join(", ");
}

// A new package's name to start from: "50 h service", "Monthly service", "3-monthly service".
export function packageNameFor(every, unit) {
  const n = Number(every);
  if (!(n > 0)) return "";
  if (unit === "hours") return `${n} h service`;
  const one = { days: "Daily", weeks: "Weekly", months: "Monthly", years: "Yearly" }[unit];
  if (n === 1 && one) return `${one} service`;
  const per = { days: "day", weeks: "weekly", months: "monthly", years: "yearly" }[unit];
  return per ? `${n}-${per} service` : `Every ${n} ${unit} service`;
}

// Which of the picked tasks can't join a package (an item's, by use, a round), and why.
export function cantJoin(tasks) {
  return tasks.filter((t) => t.why_not);
}

// ---- the LSA: what the tasks need ------------------------------------------------------

// What a set of tasks needs together (the tasks ticked, a visit): labour hours by
// trade (a line with no trade takes its task's), the tools (each once, the most
// any task needs), the spares to stage and the consumables (quantities added
// up), and the permits. The same sums as the server's lsa_rollup (a package's
// read).
export function lsaRollup(tasks = []) {
  const labour = new Map(), tools = new Map(), spares = new Map(), consumables = new Map(), permits = [];
  for (const t of tasks) {
    const r = t.resources || {};
    for (const x of r.labour || []) {
      const trade = x.trade || t.trade || "";
      const row = labour.get(trade.toLowerCase()) || { trade, hours: 0, people: 0 };
      row.hours += (x.people || 1) * (x.hours || 0);
      row.people = Math.max(row.people, x.people || 1);
      labour.set(trade.toLowerCase(), row);
    }
    for (const x of r.tools || []) {
      const row = tools.get(x.name.toLowerCase()) || { name: x.name, qty: null };
      if (x.qty != null) row.qty = Math.max(row.qty || 0, x.qty);
      tools.set(x.name.toLowerCase(), row);
    }
    for (const x of r.spares || []) {
      const key = x.part_id || x.name.toLowerCase();
      const row = spares.get(key) || { part_id: x.part_id || null, part_number: x.part_number || null, name: x.name, qty: 0 };
      row.qty += x.qty || 0;
      spares.set(key, row);
    }
    for (const x of r.consumables || []) {
      const key = `${x.name.toLowerCase()}|${(x.unit || "").toLowerCase()}`;
      const row = consumables.get(key) || { name: x.name, unit: x.unit || "", qty: 0, cost: null };
      row.qty += x.qty || 0;
      if (x.cost != null) row.cost = (row.cost || 0) + x.cost;
      consumables.set(key, row);
    }
    for (const p of r.access?.permits || []) if (!permits.some((q) => q.toLowerCase() === p.toLowerCase())) permits.push(p);
  }
  const r2 = (v) => Math.round(v * 100) / 100;
  const az = (a, b) => a.name.localeCompare(b.name, "en", { sensitivity: "base", numeric: true });
  const rows = [...labour.values()].map((x) => ({ ...x, hours: r2(x.hours) }));
  return {
    tasks: tasks.length,
    labour_hours: r2(rows.reduce((n, x) => n + x.hours, 0)),
    labour: rows.sort((a, b) => b.hours - a.hours || a.trade.localeCompare(b.trade)),
    tools: [...tools.values()].sort(az),
    spares: [...spares.values()].map((x) => ({ ...x, qty: r2(x.qty) })).sort(az),
    consumables: [...consumables.values()].map((x) => ({ ...x, qty: r2(x.qty), cost: x.cost == null ? null : r2(x.cost) })).sort(az),
    permits,
  };
}

// A rollup as lines to read: [{label, text}], only those with something in them.
// labourLabel: what the labour line is called ("Labour per visit" where the tasks'
// own intervals differ, so it isn't read as a year's).
export function rollupLines(rollup, labourLabel = "Labour") {
  if (!rollup) return [];
  const out = [];
  if (rollup.labour_hours) {
    const by = rollup.labour.map((x) => `${x.trade || "no trade set"} ${num(x.hours)} h`).join(", ");
    out.push({ label: labourLabel, text: `${num(rollup.labour_hours)} h${by ? ` (${by})` : ""}` });
  }
  if (rollup.tools.length) out.push({ label: "Tools", text: rollup.tools.map((x) => lineText("tools", x)).join(", ") });
  if (rollup.spares.length) out.push({ label: "Spares to stage", text: rollup.spares.map((x) => lineText("spares", x)).join(", ") });
  if (rollup.consumables.length) out.push({ label: "Consumables", text: rollup.consumables.map((x) => lineText("consumables", x)).join(", ") });
  if (rollup.permits?.length) out.push({ label: "Permits", text: rollup.permits.join(", ") });
  return out;
}

// How many times a year a task is done: 365.25 ÷ its interval in days. null when nothing says: it's
// raised by an event, or counted by use (run hours).
export function yearlyCount(t) {
  const days = !t.on_event && t.unit !== "hours" && DAYS[t.unit] && t.interval > 0 ? t.interval * DAYS[t.unit] : null;
  return days ? 365.25 / days : null;
}

// A position's labour in a year, from its tasks' LSA and intervals: each
// calendar task's labour hours × 365.25 ÷ its interval in days, added up.
// Tasks raised by an event, or counted by use (run hours), have no yearly
// count: left out and counted (onEvent, byUse). spareLines: the spare lines
// across its tasks.
export function annualLsa(tasks = []) {
  let hours = 0, onEvent = 0, byUse = 0, spareLines = 0, counted = 0;
  for (const t of tasks) {
    const r = t.resources;
    if (!r) continue;
    spareLines += (r.spares || []).length;
    if (!r.labour_hours) continue;
    if (t.on_event) { onEvent += 1; continue; }
    const days = DAYS[t.unit] && t.unit !== "hours" ? t.interval * DAYS[t.unit] : null;
    if (!days) { byUse += 1; continue; }
    hours += (r.labour_hours * 365.25) / days;
    counted += 1;
  }
  return { hours: Math.round(hours * 10) / 10, counted, onEvent, byUse, spareLines };
}

// The labour a year by trade, from each task's labour per visit and how often it's
// done: hours a visit × visits a year (365.25 days ÷ its interval in days; a week
// is 52.18 visits a year). Tasks raised by an event, or counted by use (run hours),
// have no fixed visits a year: left out and named. rates: [{trade, rate}] (the
// workspace's trade rates); a trade with a rate gets its cost a year.
export function labourYear(tasks = [], rates = []) {
  const key = (x) => String(x || "").split(/\s+/).filter(Boolean).join(" ").toLowerCase();
  const rateOf = new Map((rates || []).filter((r) => r.rate != null).map((r) => [key(r.trade), r.rate]));
  const by = new Map();
  const leftOut = [];
  let counted = 0;
  for (const t of tasks) {
    const lines = t.resources?.labour || [];
    if (!lines.length) continue;
    const perYear = yearlyCount(t);
    if (!perYear) { leftOut.push(t.name); continue; }
    counted += 1;
    for (const x of lines) {
      const trade = x.trade || t.trade || "";
      const row = by.get(key(trade)) || { trade, hours: 0 };
      row.hours += (x.people || 1) * (x.hours || 0) * perYear;
      by.set(key(trade), row);
    }
  }
  const rows = [...by.entries()].map(([k, x]) => {
    const rate = rateOf.get(k);
    return { trade: x.trade, hours: Math.round(x.hours * 100) / 100, cost: rate == null || !x.trade ? null : Math.round(x.hours * rate * 100) / 100 };
  }).sort((a, b) => b.hours - a.hours || a.trade.localeCompare(b.trade));
  const priced = rows.filter((x) => x.cost != null);
  return {
    counted, leftOut, rows,
    hours: Math.round(rows.reduce((n, x) => n + x.hours, 0) * 100) / 100,
    cost: priced.length ? Math.round(priced.reduce((n, x) => n + x.cost, 0) * 100) / 100 : null,
    unpriced: rows.filter((x) => x.cost == null).map((x) => x.trade || "no trade set"),
  };
}

// labourYear in words, one line: "25.4 h (Operator 10.4 h, …), about $2,128 at trade
// rates. Left out, no fixed interval: Flow test." "" when nothing counts.
export function labourYearText(y) {
  if (!y || (!y.counted && !y.leftOut.length)) return "";
  const tenth = (v) => formatDecimals(v, { max: 1 });
  const head = y.counted
    ? `${tenth(y.hours)} h${y.rows.length ? ` (${y.rows.map((x) => `${x.trade || "no trade set"} ${tenth(x.hours)} h`).join(", ")})` : ""}`
    : "none with a fixed interval";
  const cost = y.cost != null
    ? `, about ${formatCost(y.cost, undefined, { sig: 4 })} at trade rates${y.unpriced.length ? ` (no rate yet: ${y.unpriced.join(", ")})` : ""}`
    : "";
  const left = y.leftOut.length ? `. Left out, no fixed interval: ${shortList(y.leftOut, 3)}` : "";
  return `${head}${cost}${left}.`;
}

export function annualText(a) {
  if (!a || (!a.counted && !a.spareLines && !a.onEvent && !a.byUse)) return "";
  const left = [a.onEvent ? `${a.onEvent} raised by an event` : null, a.byUse ? `${a.byUse} counted by use` : null].filter(Boolean);
  return `Annual labour: ${num(a.hours)} h; spares: ${a.spareLines} line${a.spareLines === 1 ? "" : "s"}`
    + (left.length ? ` (left out: ${left.join(", ")})` : "");
}

// The table as CSV: every column, with the tools, spares and consumables named
// (not counted) and the labour lines in full.
// Last, where the task is from the row exported down ("Skid › Pump set 1"): the RCM and FME(C)A sheet's
// Position, so the files join on it. `where`: {paths: Map(position id → path)} (exportWhere.js); without
// one, what the task's own place says it's in.
export const PATH_COLUMN = "Position path";
export const pathOf = (t, where) => where?.paths?.get(t.subject?.id) || [t.subject?.within, t.subject?.name].filter(Boolean).join(" › ");
export function lsaRows(tasks, where = null) {
  const cols = TASK_COLUMNS.filter((c) => c.id !== "tools" && c.id !== "spares" && c.id !== "consumables");
  const head = [...cols.map((c) => (c.id === "hours" ? "Labour (h)" : c.label)), "Labour", "Tools", "Spares", "Consumables", "Duration (h)", "Downtime (h)", "Permits", "Instructions", PATH_COLUMN];
  const rows = tasks.map((t) => {
    const r = t.resources || {};
    const names = (kind) => (r[kind] || []).map((x) => lineText(kind, x)).join("; ");
    return [
      ...cols.map((c) => (c.id === "hours" ? r.labour_hours || "" : c.id === "cost" ? t.cost?.amount ?? "" : c.num ? (cellText(t, c.id) === "" ? "" : Number(cellText(t, c.id))) : cellText(t, c.id))),
      names("labour"), names("tools"), names("spares"), names("consumables"),
      r.duration_hours ?? "", r.access?.downtime_hours ?? "", (r.access?.permits || []).join("; "), t.instructions || "", pathOf(t, where),
    ];
  });
  return [head, ...rows];
}
export const lsaCsv = (tasks, _rates = null, where = null) => sheetCsv(lsaRows(tasks, where));

// ---- a task's LSA, edited ---------------------------------------------------------------
// Each section is edited as rows of text (what the inputs hold) and saved
// cleaned: a row with nothing in it is dropped, numbers are numbers, blanks are
// left out. null: the section is empty (it clears).

const n = (v) => (v === "" || v == null ? null : Number(v));
const filled = (o) => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== "" && v != null));

// A line of a task's needs begun and not ready to keep, where it's kept as you go: a trade with no hours
// yet, which would go in as 0 h. What to do about it, in words, else null.
export function needsUnfinished(draft) {
  const x = (draft?.labour || []).find((l) => (l.trade || "").trim() && String(l.hours ?? "").trim() === "");
  return x ? `Give the hours for ${x.trade.trim()} to save it.` : null;
}

// The labour typed on a new task's Labour boxes (hours and a trade, one person), as its LSA keeps
// it, or null with no hours: saved with the task, never dropped (PLN-HND-01).
export function typedLabour(hours, trade = "") {
  return Number(hours) > 0 ? cleanSection("labour", [{ hours, trade, people: 1 }]) : null;
}

export function cleanSection(kind, value) {
  if (kind === "labour") {
    const rows = (value || []).filter((x) => String(x.hours ?? "").trim() !== "" || (x.trade || "").trim())
      .map((x) => ({ trade: (x.trade || "").trim(), people: n(x.people) ?? 1, hours: n(x.hours) ?? 0 }));
    return rows.length ? rows : null;
  }
  if (kind === "tools") {
    const rows = (value || []).filter((x) => (x.name || "").trim())
      .map((x) => filled({ name: x.name.trim(), qty: n(x.qty), note: (x.note || "").trim(), point_id: x.point_id || null }));
    return rows.length ? rows : null;
  }
  if (kind === "spares") {
    const rows = (value || []).filter((x) => x.part_id || (x.name || "").trim())
      .map((x) => filled({ part_id: x.part_id || null, name: (x.name || "").trim(), qty: n(x.qty) ?? 1 }));
    return rows.length ? rows : null;
  }
  if (kind === "consumables") {
    const rows = (value || []).filter((x) => (x.name || "").trim())
      .map((x) => filled({ name: x.name.trim(), qty: n(x.qty) ?? 1, unit: (x.unit || "").trim(), cost: n(x.cost) }));
    return rows.length ? rows : null;
  }
  if (kind === "access") {
    const permits = String(value?.permits || "").split(",").map((x) => x.trim()).filter(Boolean);
    const out = filled({ downtime_hours: n(value?.downtime_hours), isolation: (value?.isolation || "").trim(),
      access_equipment: (value?.access_equipment || "").trim() });
    if (permits.length) out.permits = permits;
    return Object.keys(out).length ? out : null;
  }
  if (kind === "method") return (value || "").trim() || null;
  if (kind === "duration_hours") return n(value);
  return null;
}

// A section as the inputs hold it (text), from the task's resources.
export function sectionDraft(kind, resources = {}) {
  const s = (v) => (v == null ? "" : String(v));
  if (kind === "labour") return (resources.labour || []).map((x) => ({ trade: x.trade || "", people: s(x.people), hours: s(x.hours) }));
  if (kind === "tools") return (resources.tools || []).map((x) => ({ name: x.name, qty: s(x.qty), note: x.note || "", point_id: x.point_id || "" }));
  if (kind === "spares") return (resources.spares || []).map((x) => ({ part_id: x.part_id || "", name: x.name || "", qty: s(x.qty), part_number: x.part_number || "" }));
  if (kind === "consumables") return (resources.consumables || []).map((x) => ({ name: x.name, qty: s(x.qty), unit: x.unit || "", cost: s(x.cost) }));
  if (kind === "access") {
    const a = resources.access || {};
    return { downtime_hours: s(a.downtime_hours), permits: (a.permits || []).join(", "), isolation: a.isolation || "", access_equipment: a.access_equipment || "" };
  }
  if (kind === "method") return resources.method || "";
  if (kind === "duration_hours") return s(resources.duration_hours);
  return "";
}

// A part in one line: "PK-7 Probe kit"; its name alone when the number is already in it.
export function partLabel(p) {
  const [number, name] = [String(p?.part_number || "").trim(), String(p?.name || "").trim()];
  return !number || name.toLowerCase().includes(number.toLowerCase()) ? name : `${number} ${name}`.trim();
}

// A spare typed on a task, as a new part's fields: the code in it ("DK-40") as the part number.
export function partStart(name) {
  const text = String(name || "").trim();
  return { part_number: text.split(/\s+/).find((w) => /\d/.test(w) && /[a-z]/i.test(w)) || text, name: text };
}

// A task with where it is, so six "Check the motor" tasks can be told apart:
// "Check the motor (Pump 3 › Drive motor)".
export function taskOnText(t) {
  const on = [t?.subject?.within, t?.subject?.name].filter(Boolean).join(" › ");
  return on ? `${t.name} (${on})` : t?.name || "";
}
