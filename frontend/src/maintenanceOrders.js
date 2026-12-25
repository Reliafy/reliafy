// Maintenance › Orders and Packages: where they live, and the pure logic behind
// their lists (no React, so the tests can hold it).

import { horizonText, sameHorizon, validHorizon, wholeDays } from "./horizon.js";
import { lateBy, lateVisit } from "./visitLate.js";

export const ORDERS_PATH = "/maintenance/work-orders";
export const PACKAGES_PATH = "/maintenance/packages";
export const PERFORMANCE_PATH = "/maintenance/performance";
// The work a law, a regulation or a standard requires: its list (legalWork.js), and the mark on what does some.
export const LEGAL_PATH = "/maintenance/required-by-law";
export const LEGAL_MARK = "Required by law";
export const PLANS_PATH = "/maintenance/plans";
export const CALENDAR_PATH = "/maintenance/calendar";
export const STORES_PATH = "/maintenance/stores";
export const packagePath = (id) => `${PACKAGES_PATH}/${encodeURIComponent(id)}`;
export const workOrderPath = (id) => `${ORDERS_PATH}/${encodeURIComponent(id)}`;
// Packages are made where the tasks are: the Explorer's Maintenance tab on the tree picked, isolated to
// it (root=) with its top row picked so its tasks are there to tick. Without root= a built
// item's tree opened on an empty Explorer.
export const packageTasksOn = (id) =>
  `/asset-register/explorer?${new URLSearchParams({ arrange: "positions", tab: "maintenance", root: id, sel: id })}`;

// The Orders page's tabs, in order; Open is the default.
export const ORDER_TABS = [
  { id: "open", label: "Open" },
  { id: "due", label: "Due soon" },
  { id: "closed", label: "Closed" },
];
export const orderTab = (raw) => (ORDER_TABS.some((t) => t.id === raw) ? raw : "open");

// The Orders page on one tab, with any filters (?location=): the Open tab is the
// page's own address.
export function ordersPath(tab = "open", params = {}) {
  const q = new URLSearchParams();
  if (tab && tab !== "open") q.set("tab", tab);
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
  const s = q.toString();
  return s ? `${ORDERS_PATH}?${s}` : ORDERS_PATH;
}

// How far ahead "due" looks (Due soon, Generate work orders, Home's "due in …" and the Assets
// list's Due column): one Horizon choice, any number of days or weeks, presets as shortcuts.
// The server looks at most 366 days ahead (routers/maintenance.py), and counts whole days.
export const DUE_PRESETS = [{ value: 7, unit: "days" }, { value: 30, unit: "days" }, { value: 90, unit: "days" }];
export const DUE_UNITS = ["days", "weeks"];
export const DUE_MAX = { value: 366, unit: "days" };
export const DUE_MAX_WHY = "the longest the due list looks ahead";
export const DUE_DEFAULT = { value: 30, unit: "days" };
// Remembered per viewer, on this device: the same choice on Orders, Home and Assets.
export const DUE_HORIZON_KEY = "reliafy.dueHorizon";
const DUE_CHECK = { units: DUE_UNITS, whole: true, max: DUE_MAX };

// The horizon a remembered or linked value makes, or the default.
export const dueHorizonOf = (h) => validHorizon(h, { ...DUE_CHECK, fallback: DUE_DEFAULT });

// Due soon's horizon: from the address (?days=45 or ?weeks=6; any number up to the limit), else
// the viewer's remembered choice, else 30 days.
export function dueHorizon(params, remembered = null) {
  for (const unit of DUE_UNITS) {
    const raw = params?.get?.(unit);
    if (raw != null && raw !== "") return dueHorizonOf({ value: Number(raw), unit });
  }
  return dueHorizonOf(remembered);
}

// The address keys for a horizon: {days: "45", weeks: ""}; the default is the page's own address.
export function dueHorizonParams(h) {
  const out = Object.fromEntries(DUE_UNITS.map((u) => [u, ""]));
  if (h && !sameHorizon(h, DUE_DEFAULT)) out[h.unit] = String(h.value);
  return out;
}

// The whole days the server is asked for.
export const dueDays = (h) => Math.min(DUE_MAX.value, wholeDays(dueHorizonOf(h)));

// The horizon an answer used, in words: the viewer's choice when the answer is for it ("6 weeks"),
// else the server's days ("30 days"), so a result never claims a horizon it wasn't read for.
export function dueWithinText(usedDays, chosen = null) {
  if (chosen && Number(usedDays) === dueDays(chosen)) return horizonText(dueHorizonOf(chosen));
  return horizonText({ value: Number.isFinite(Number(usedDays)) && usedDays != null ? Number(usedDays) : DUE_DEFAULT.value, unit: "days" });
}

const DAY = 86400000;

// Whole days from `from` to `to` (ISO dates); null when either is missing.
export function daysBetween(from, to) {
  if (!from || !to) return null;
  const a = Date.parse(`${String(from).slice(0, 10)}T00:00:00Z`);
  const b = Date.parse(`${String(to).slice(0, 10)}T00:00:00Z`);
  if (Number.isNaN(a) || Number.isNaN(b)) return null;
  return Math.round((b - a) / DAY);
}

// How late an open work order is, in days (null: it isn't). Overdue is the
// server's call (one rule everywhere); a package visit's own count wins.
export function daysLate(wo, today) {
  if (!wo?.overdue) return null;
  if (Number.isFinite(wo.days_late) && wo.days_late > 0) return wo.days_late;
  const d = daysBetween(wo.due, today);
  return d && d > 0 ? d : null;
}

// Whether a work order is still to be done (open, planned, in progress or waiting): while it is, it can
// be edited or cancelled.
export const isOpenOrder = (wo) => ["open", "planned", "in_progress", "waiting"].includes(wo?.status);

// What cancelling leaves out, for its dialog: the lines answered on a package's visit, and the parts
// already taken from stock. "" when there's nothing to say.
export function cancelNote(wo) {
  const answered = wo?.lines_answered ?? (wo?.lines || []).filter((l) => l.state && l.state !== "todo").length;
  const issued = (wo?.parts || []).filter((p) => p.stock?.returns).length;
  return [
    answered > 0 && `${answered === 1 ? "1 line is" : `${answered} lines are`} already answered: cancelling records no work done on ${answered === 1 ? "it" : "them"}.`,
    issued > 0 && `Parts taken from stock stay out. To put them back, remove their ${issued === 1 ? "line" : "lines"} under Labour, parts and costs.`,
  ].filter(Boolean).join(" ");
}

export const lateText = (days) => (days == null ? "" : days === 1 ? "1 day late" : `${days} days late`);

// How late a work order is, in words: "3 days late", or "10 h late" for a package's visit its hour meter decides.
export function orderLateText(wo, today) {
  if (!wo?.overdue) return "";
  const by = lateBy(wo, daysLate(wo, today) || 0);
  return by && `${by} late`;
}

// The package a job is a visit of, for the line under its title: "" when the title is the package's own name,
// as a visit's is until somebody changes it.
export const orderPackage = (wo) => (wo?.package && wo.package.name !== wo.title ? wo.package.name : "");

// A work order as a phone shows it, under its "#12 Title": when, then where
// ("18 days late · Pool Area", "Due 4 Dec 2026 · Media filter"). `late` marks the
// first part as late (the words say it too). Where: its location, else what it's on.
export function orderCardMeta(wo, today = null, fmt = (d) => d) {
  const late = !!wo?.overdue;
  const when = orderLateText(wo, today) || (wo?.overdue ? "Late" : wo?.due ? `Due ${fmt(wo.due)}` : "No due date");
  return { when, late, where: wo?.location?.name || wo?.subject?.name || "" };
}

// The Open tab's two sections: the overdue ones, most late first, then the rest
// in the order the server gives (by due date, those with none last).
export function splitOpen(rows = [], today = null) {
  const overdue = [];
  const open = [];
  for (const w of rows) (w.overdue ? overdue : open).push(w);
  overdue.sort((a, b) => (daysLate(b, today) ?? 0) - (daysLate(a, today) ?? 0) || a.number - b.number);
  return { overdue, open };
}

// A package work order's progress ("13 of 29 lines"), or "".
export function linesText(wo) {
  if (!wo?.lines_total) return "";
  return `${wo.lines_answered || 0} of ${wo.lines_total} ${wo.lines_total === 1 ? "line" : "lines"}`;
}

// Where an open work order came from: a package's visit, a task, or by hand.
export function orderKind(wo) {
  if (wo?.package) return "package";
  return wo?.type === "preventive" ? "task" : "hand";
}
// The Open tab's Kind filter: one of those, or the ones that do a task required by law ("law"), wherever they came from.
export const isOfKind = (wo, kind) => !kind || (kind === "law" ? !!wo?.by_law : orderKind(wo) === kind);

// The late work in the one wording Home, Orders and Assets share, from the
// server's one count of it (Maintenance.late_counts: `late` on the overview and
// on each asset): "27 work orders late · 5 tasks overdue with no work order".
// A task with a work order open counts as its work order, so nothing is counted
// twice. `worst`: how late the latest is ("33 days"), said after the work orders
// ("27 work orders late (by up to 33 days)"). "" when nothing is late.
export function lateWorkText(late, { worst = "" } = {}) {
  const wos = late?.work_orders_late || 0;
  const tasks = late?.tasks_overdue_without_work_order || 0;
  const by = worst ? ` (by up to ${worst})` : "";
  return [
    wos ? `${plural(wos, "work order", "work orders")} late${by}` : null,
    tasks ? `${plural(tasks, "task", "tasks")} overdue with no work order` : null,
  ].filter(Boolean).join(" · ");
}

// How late the latest of the open work orders is: "33 days"; "10 h" when only hour meters say any is.
function worstLate(open, today) {
  const overdue = open.filter((w) => w.overdue);
  const byDate = overdue.filter((w) => !(w.by_meter?.over > 0));
  const days = Math.max(0, ...byDate.map((w) => daysLate(w, today) || 0));
  if (days) return lateBy({}, days);
  return overdue.filter((w) => !byDate.includes(w)).sort((a, b) => b.by_meter.over - a.by_meter.over).map((w) => lateBy(w))[0] || "";
}

// What falls due within `days`, apart from what's late (lateWorkText says that): the open work orders, and the tasks
// that have none yet. The due list (`due`) is of tasks, so it isn't a count of jobs: three checks in one weekly visit
// are three rows of it and one work order, and a job raised by hand isn't in it.
export function dueAhead({ open = [], due = [], today = null, days = null } = {}) {
  const within = (w) => { const d = daysBetween(today, w.due); return d != null && d >= 0 && (days == null || d <= days); };
  return {
    orders: (open || []).filter((w) => !w.overdue && within(w)).length,
    tasks: (due || []).filter((t) => !t.overdue && !t.open_work_order).length,
  };
}

// The answer first, above the tabs: "38 open work orders. 27 work orders late (by
// up to 33 days) · 5 tasks overdue with no work order. 11 more due in the next 30
// days, and 4 tasks with no work order yet." `late`: the overview's late counts (lateWorkText).
export function ordersSummary({ open = [], due = null, horizon = DUE_DEFAULT, today = null, late = null } = {}) {
  let text = open.length ? `${plural(open.length, "open work order", "open work orders")}.` : "No open work orders.";
  const lateWork = lateWorkText(late, { worst: worstLate(open, today) });
  text += lateWork ? ` ${lateWork}.` : open.length ? " None late." : "";
  if (!due) return text;
  const h = typeof horizon === "number" ? { value: horizon, unit: "days" } : horizon;
  const next = `due in the next ${horizonText(h)}`;
  const ahead = dueAhead({ open, due, today, days: wholeDays(h) });
  const more = lateWork ? " more" : "";
  if (ahead.orders) return `${text} ${ahead.orders}${more} ${next}${ahead.tasks ? `, and ${plural(ahead.tasks, "task", "tasks")} with no work order yet` : ""}.`;
  if (ahead.tasks) return `${text} ${plural(ahead.tasks, `${more.trim()} task`.trim(), `${more.trim()} tasks`.trim())} ${next} with no work order yet.`;
  return `${text} ${lateWork ? "Nothing else" : "Nothing"} ${next}.`;
}

// The tasks Due soon can't list, for want of a record to date them by (the overview's `undated`), at a
// place when one is picked: [{id, name, where: "Chemical dosing › CD-201", why, position}]. The why as
// people say it: "an hours counter on the position", "counter readings".
export function undatedRows(undated = [], locationId = null) {
  return (undated || []).filter((t) => inArea(t, locationId)).map((t) => ({
    id: t.id, name: t.name, where: [t.subject?.within, t.subject?.name].filter(Boolean).join(" › "),
    why: String(t.why || "").replace(/^needs /, "").replace(/^a (?=[aeiou]|hour)/i, "an "),
    position: t.subject?.kind === "position" ? t.subject.id : null,
  }));
}

// Due soon, grouped: each package's tasks under it (by name), then the tasks in
// none. Each group keeps the server's order (soonest first).
export function groupDue(rows = []) {
  const groups = new Map();
  const loose = [];
  for (const t of rows) {
    if (t.package?.id) {
      if (!groups.has(t.package.id)) groups.set(t.package.id, { key: t.package.id, package: t.package, tasks: [] });
      groups.get(t.package.id).tasks.push(t);
    } else loose.push(t);
  }
  const out = [...groups.values()].sort((a, b) =>
    (a.package.name || "").localeCompare(b.package.name || "") || a.key.localeCompare(b.key));
  if (loose.length) out.push({ key: "none", package: null, tasks: loose });
  return out;
}

// Whether a group's visit can be raised from its heading: not while the package's work order is open (the next visit
// is raised once it's closed), nor with a job for every task already.
export const canRaise = (g) => !!g.package && g.package.active !== false && !g.package.open_work_order
  && !g.tasks.every((t) => t.open_work_order);

// What "Create work orders" will raise for these due tasks: one per active
// package with a task still to raise (its visit), one per task in no package. A
// paused package's tasks wait for it; a task with a work order open has one, and
// so has a package: its next visit is raised once that one is closed.
export function createPlan(rows = []) {
  const packages = new Set();
  let tasks = 0;
  for (const t of rows) {
    if (t.open_work_order || t.package?.open_work_order || t.held) continue;
    if (t.package?.id) {
      if (t.package.active !== false) packages.add(t.package.id);
    } else tasks += 1;
  }
  return { packages: packages.size, tasks, total: packages.size + tasks };
}

const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

// Whether a due task's work is in an area (a site and the places inside it): its
// location ({id, path: [{id}]}: the position's place, set or inherited, or where its item
// is) is the area or inside it. No area: everything is.
export function inArea(row, locationId) {
  if (!locationId) return true;
  const loc = row?.location || row?.at?.location;
  if (!loc) return false;
  return loc.id === locationId || (loc.path || []).some((a) => a.id === locationId);
}

// The words a due task is found by: its name, what it's on and what that sits in, its
// package and where it is ("Riverside" finds every task at the Riverside site).
export function dueSearchText(t) {
  const loc = t?.location || t?.at?.location;
  return [t?.name, t?.subject?.name, t?.subject?.within, t?.package?.name, loc?.display, loc?.name].filter(Boolean);
}

// "Create 2 work orders", and what they are: "1 package visit, 1 task".
export function createLabel(plan) {
  return `Create ${plural(plan.total, "work order", "work orders")}`;
}
export function createDetail(plan) {
  const bits = [];
  if (plan.packages) bits.push(plural(plan.packages, "package visit", "package visits"));
  if (plan.tasks) bits.push(plural(plan.tasks, "task", "tasks"));
  return bits.join(", ");
}

// What a closed work order's actions did, in words; a cancelled one says so.
export function doneText(wo) {
  if (wo?.status === "cancelled") return "Cancelled";
  const words = [];
  for (const a of wo?.done || []) {
    const w = a.kind === "inspect"
      ? (a.finding === "ok" ? "Checked, nothing done" : a.finding === "found_failed" ? "Inspected, found failed"
        : a.finding === "degraded" ? "Inspected, found degraded" : "Inspected")
      : a.kind === "replace" ? "Replaced" : a.kind === "repair" ? "Repaired" : "Other work";
    if (!words.includes(w)) words.push(w);
  }
  return words.length ? words.join(", ") : "Closed";
}

// A package's status in words for its list.
export function packageStatusText(p) {
  if (p?.status === "retired") return "Retired";
  if (p?.status === "paused") return p.pause?.text ? p.pause.text[0].toUpperCase() + p.pause.text.slice(1) : "Paused";
  if (lateVisit(p)) return "Visit late";
  return "Active";
}

// A package's next visit for its list: the next one planned, or, paused with a
// return date, its first visit once it's back (as its page says), else null.
export function packageNextVisit(p) {
  if (p?.next_visit) return { on: p.next_visit, afterPause: false };
  if (p?.status === "paused" && p.after_pause) return { on: p.after_pause, afterPause: true };
  return null;
}

// A pause as its dates: "3 Dec 2026 – 1 Jan 2027", "from 3 Dec 2026" (no return
// date). `fmt` writes one date.
export function pauseRangeText(pause, fmt) {
  if (!pause) return "";
  const on = pause.on ? fmt(pause.on) : "";
  const until = pause.until ? fmt(pause.until) : "";
  if (on && until) return `${on} – ${until}`;
  if (until) return `until ${until}`;
  return on ? `from ${on}, no return date` : "";
}

// The tone of a package's status chip (status in a table is a Chip, SectionList.md): a late visit is
// danger, paused a caveat (warning), active success, retired neutral.
export function packageStatusTone(p) {
  if (p?.status === "retired") return "neutral";
  if (p?.status === "paused") return "warning";
  if (lateVisit(p)) return "danger";
  return "success";
}

// The packages list's first line: "5 packages. 3 with a visit open, 2 late.", "1 package. No visit open, 1 late."
// (a visit with no work order yet can be late too). With work orders off, only how many.
export function packagesSummary({ count = 0, open = 0, late = 0, workOrders = true } = {}) {
  if (!count) return "No packages here.";
  const text = `${plural(count, "package", "packages")}.`;
  if (!workOrders) return text;
  return `${text} ${open ? `${open} with a visit open` : "No visit open"}${late ? `, ${late} late` : ""}.`;
}

// Packages listed: top packages with their layers after them, as the server
// sorts them; `query` matches the name, what it's on, the parent's name or the
// cadence in words.
export function packageMatches(p, query) {
  const q = String(query || "").trim().toLowerCase();
  if (!q) return true;
  return [p.name, p.subject?.name, p.parent?.name, p.cadence?.text, p.trade]
    .some((x) => x && String(x).toLowerCase().includes(q));
}
