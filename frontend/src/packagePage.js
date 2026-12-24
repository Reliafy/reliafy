// A work package's own page (Maintenance › Packages › one): the sentence at its
// top, and its Edit pane's form, checked, and turned into the update's body
// (only what changed). Pure: no React, so the tests can hold it.
import { cadenceWords, daysLate } from "./lsaTab.js";
import { lateBy, lateVisit } from "./visitLate.js";
import { taskEveryText } from "./taskEvery.js";
import { doneText } from "./maintenanceOrders.js";
import { formatDay } from "./dates.js";
import { formatDecimals } from "./format.js";
import { exactCost } from "./money.js";
import { visitHeldOn } from "./visitMoves.js";
import { CALENDAR, cadenceOf, formFromPackage, howOftenProblem, packageBody } from "./howOften.js";

// A package's cadence is edited with the shared "How often" control (HowOften.jsx).
export const PACKAGE_UNITS = CALENDAR;
// The units a package's edit offers: it stays on the calendar, or on operating hours, for good.
export const unitsFor = (pkg) => (pkg?.cadence?.unit === "hours" ? ["hours"] : PACKAGE_UNITS);

const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

// "Sat 14 Nov" (with the year when it isn't `today`'s).
export function visitDay(iso, today = null) {
  if (!iso) return "";
  const sameYear = !!today && String(today).slice(0, 4) === String(iso).slice(0, 4);
  return formatDay(iso, { weekday: true, year: !sameYear }) || String(iso);
}

// A package as its page shows it with work management turned off (workManagement.js): a
// plan of visits, with no open or recent work orders (kept, only hidden). On: as it came.
export function packageWithoutWorkOrders(pkg, workOrders = true) {
  if (workOrders || !pkg) return pkg;
  return {
    ...pkg, open_work_order: null, work_orders: [],
    next_visits: (pkg.next_visits || []).map((v) => ({ ...v, open_work_order: null })),
  };
}

// The page's first line, the answer first: "Every Saturday, next visit Sat 14 Nov", "Every month on the
// 10th, visit of Thu 10 Sep still to do; 3 visits late, by 66 days".
export function packageSentence(pkg, today = null) {
  if (!pkg) return "";
  const cadence = cadenceWords(pkg) || "No timing set";
  if (pkg.status === "retired") {
    return `Retired${pkg.retired_reason ? `: ${pkg.retired_reason}` : ""}.${pkg.cadence?.text ? ` It visited ${pkg.cadence.text}.` : ""}`;
  }
  const parts = [cadence + (pkg.parent ? `, on ${pkg.parent.name}'s visits` : "")];
  if (pkg.status === "paused") {
    parts[0] += `; ${pkg.pause?.text || "paused"}`;
    return parts[0] + ".";
  }
  const wo = pkg.open_work_order;
  if (wo) parts[0] += `, visit of ${visitDay(visitHeldOn(wo), today)} open (#${wo.number})`;
  else if (pkg.owed_visit) {
    const until = !pkg.owed_visit.late && pkg.owed_visit.on_time_until;
    parts[0] += `, visit of ${visitDay(visitHeldOn(pkg.owed_visit), today)} still to do${until ? `, on time until ${visitDay(until, today)}` : ""}`;
  } else if (pkg.next_visit) parts[0] += `, next visit ${visitDay(pkg.next_visit, today)}`;
  else parts[0] += ", no visit due";
  const late = daysLate(pkg, today);
  if (late > 0) {
    const visit = lateVisit(pkg);
    const missed = Math.max(1, visit?.visits_missed || 0);
    parts.push(`${plural(missed, "visit")} late, by ${lateBy(visit, late)}`);
  }
  if (pkg.season && pkg.in_season === false) parts.push(`out of season (${pkg.season.text})`);
  return parts.join("; ") + ".";
}

// Its on-time window in words: in days, or by the hour meter; in hours on a package that goes by
// dates it's kept but can't be counted.
export function onTimeText(pkg) {
  const tol = pkg?.tolerance;
  if (!tol?.amount) return "";
  const n = plural(Number(tol.amount), tol.unit === "hours" ? "hour" : "day");
  if (tol.unit !== "hours") return `${n} after the visit date`;
  return tol.enforced ? `${n} after the visit is due, on its hour meter`
    : `${n} after the visit date (not counted: its visits are on dates)`;
}

// A task's own interval, with its second limit: "every 500 hours or 6 months", "every month", "the first Saturday of every month".
export const everyText = (task) => (task.rule_text ? taskEveryText(task) : `every ${taskEveryText(task).replace(/^1 /, "")}`);

// A visit rule in words, for a task's row: "every visit", "every 4th visit (the first, then every 4th)".
export function ruleOf(task) {
  return task?.visit_rule === "nth" && task.every_nth ? { rule: "nth", nth: String(task.every_nth) } : { rule: "every", nth: "" };
}

// The Edit pane's starting values, from the package as read.
export function initialForm(pkg) {
  return {
    name: pkg?.name || "",
    timing: pkg?.timing || "fixed",
    how: formFromPackage(pkg),
    tolerance: pkg?.tolerance?.amount != null ? String(pkg.tolerance.amount) : "0",
    toleranceUnit: pkg?.tolerance?.unit || "days",
    trade: pkg?.trade || "",
    notes: pkg?.notes || "",
    // Each visit's call-out and setup, besides its tasks (backend/maintenance/visit_costs.py).
    visitCost: pkg?.visit_cost != null ? String(pkg.visit_cost) : "",
    rules: Object.fromEntries((pkg?.tasks || []).map((t) => [t.task_id, ruleOf(t)])),
    // A shutdown (backend/maintenance/shutdowns.py): its visits take the position off-line.
    shutdown: !!pkg?.shutdown,
    shutHours: pkg?.shutdown?.duration_hours != null ? String(pkg.shutdown.duration_hours) : "",
    shutCost: pkg?.shutdown?.cost != null ? String(pkg.shutdown.cost) : "",
    shutIdle: pkg?.shutdown ? pkg.shutdown.idle_ageing !== false : true,
  };
}

// What each shutdown visit takes: "Off-line 72 h each time · costs $18,000 · idle items don't age".
export const shutdownWords = (sd) => [
  `Off-line ${formatDecimals(sd.duration_hours)} h each time`,
  sd.cost != null ? `costs ${exactCost(sd.cost)}` : null,
  sd.idle_ageing === false ? "idle items don't age" : null,
].filter(Boolean).join(" · ");

// The shutdown the form says (null: an ordinary package); its scope and dates are kept as they are.
export function shutdownOf(pkg, form) {
  if (!form.shutdown) return null;
  const was = pkg?.shutdown || {};
  return {
    duration_hours: Number(form.shutHours),
    ...(form.shutCost !== "" ? { cost: Number(form.shutCost) } : {}),
    idle_ageing: !!form.shutIdle,
    ...(was.scope ? { scope: was.scope.map((x) => x.id) } : {}),
    ...(was.dates ? { dates: was.dates } : {}),
  };
}

const whole = (v, lo, hi) => {
  const n = Number(v);
  return v !== "" && Number.isInteger(n) && n >= lo && n <= hi;
};

// What's wrong with the form, in words, or null.
export function formProblem(form, pkg) {
  if (!form.name.trim()) return "Give it a name.";
  if (!whole(cadenceOf(form.how).every, 1, 1000)) return "Every is a whole number, 1 or more.";
  const how = howOftenProblem(form.how, { wholeOnly: true });
  if (how) return how;
  if (!pkg?.parent && form.toleranceUnit === "days" && !whole(form.tolerance, 0, 366)) return "On time within is a whole number of days, 0 to 366.";
  if (!pkg?.parent && form.toleranceUnit === "hours" && !(Number(form.tolerance) >= 0)) return "On time within is a number of hours, 0 or more.";
  if (form.visitCost !== undefined && form.visitCost !== "" && !(Number(form.visitCost) >= 0)) return "A visit's cost is 0 or more.";
  if (form.shutdown) {
    if (pkg?.parent) return "A layer visits on its top package's dates: make the top package the shutdown.";
    if (!(Number(form.shutHours) > 0)) return "Say how long the shutdown takes the position off-line, in hours.";
    if (form.shutCost !== "" && !(Number(form.shutCost) >= 0)) return "The shutdown's cost is 0 or more.";
    if (form.timing !== "fixed" && !pkg?.shutdown?.dates) return "A shutdown is on the plan's dates: count the next one from The plan's dates.";
  }
  for (const [id, r] of Object.entries(form.rules)) {
    if (r.rule === "nth" && !whole(r.nth, 2, 100)) {
      const t = (pkg?.tasks || []).find((x) => x.task_id === id);
      return `${t?.name || "A task"}: every Nth visit is a whole number, 2 to 100.`;
    }
  }
  return null;
}

// The update's body: only what changed ({} when nothing did). Timing goes as a
// whole when any part of it changed, its pattern replaced (or cleared).
export function editBody(pkg, form) {
  const start = initialForm(pkg);
  const body = {};
  if (form.name.trim() !== start.name) body.name = form.name.trim();
  if (form.trade.trim() !== start.trade) body.trade = form.trade.trim();
  if (form.notes !== start.notes) body.notes = form.notes;
  if ((form.visitCost ?? "") !== start.visitCost) body.visit_cost = form.visitCost === "" ? null : Number(form.visitCost);
  if (form.timing !== start.timing || JSON.stringify(form.how) !== JSON.stringify(start.how)) {
    body.timing = pkg?.parent ? "fixed" : form.timing;
    // Counted from the day it was done: no pattern (the next is the close date plus the interval).
    Object.assign(body, packageBody(body.timing === "fixed" ? form.how : { ...form.how, ...cadenceOf(form.how), type: "interval" }));
  }
  if (!pkg?.parent && (form.tolerance !== start.tolerance || form.toleranceUnit !== start.toleranceUnit)) {
    body.tolerance = Number(form.tolerance);
    body.tolerance_unit = form.toleranceUnit;
  }
  const tasks = [];
  for (const t of pkg?.tasks || []) {
    const was = start.rules[t.task_id];
    const now = form.rules[t.task_id] || was;
    if (now.rule === was.rule && (now.rule !== "nth" || Number(now.nth) === Number(was.nth))) continue;
    tasks.push({
      task_id: t.task_id, visit_rule: now.rule, ...(now.rule === "nth" ? { every_nth: Number(now.nth) } : {}),
      suppresses: (t.suppresses || []).map((s) => s.id),
    });
  }
  if (tasks.length) body.tasks = tasks;
  const shut = shutdownOf(pkg, form);
  const wasShut = pkg?.shutdown ? shutdownOf(pkg, start) : null;
  if (JSON.stringify(shut) !== JSON.stringify(wasShut)) body.shutdown = shut;
  return body;
}

// What a recent work order's visit came to: open (late or not), or what was done.
export function outcomeText(wo) {
  if (!wo) return "";
  if (wo.status !== "closed" && wo.status !== "cancelled") return wo.overdue ? "Open, late" : "Open";
  return doneText(wo);
}

// A task's name in the Edit pane: with what it's on when another task in the
// package has the same name (a check on each of three pumps).
export function taskLabel(task, tasks = []) {
  const twins = tasks.filter((t) => t.name === task.name).length > 1;
  return twins && task.subject?.name ? `${task.name} · ${task.subject.name}` : task.name;
}

// What a visit does, in words: each task name once, with how many ("Check seal ×3, Grease").
export function visitTasksText(taskIds = [], tasks = []) {
  const byId = Object.fromEntries(tasks.map((t) => [t.task_id, t.name]));
  const counts = new Map();
  for (const id of taskIds) {
    const name = byId[id];
    if (name) counts.set(name, (counts.get(name) || 0) + 1);
  }
  return [...counts].map(([name, n]) => (n > 1 ? `${name} ×${n}` : name)).join(", ");
}
