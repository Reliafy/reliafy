// When a task falls due (Nov 2026): a task's start is the date it first falls due, then
// every interval after. Without one, it's one interval from when it was made (or last
// done). The server sends next_due, and first_due while a date set for it stands.
import { formatDecimals } from "./format.js";
import { money } from "./lsaTab.js";
import { dayText } from "./measuringPoint.js";
import { dueBasisText } from "./taskTrigger.js";

// "first due 1 Oct 2027" (a date set for it), "next due 9 Nov 2027, 6 months after it was last done"
// (what it rests on, when the task's whole record is given), or "" (by use, raised
// only by an event, or no date yet).
// plan: work management turned off (workManagement.js), a hypothetical plan's "planned".
export function dueText(task, { plan = false } = {}) {
  if (!task) return "";
  const word = plan ? "planned" : "due";
  if (task.first_due) return `first ${word} ${dayText(task.first_due)}`;
  // An hours counter with no duty and no rate yet: the date is only as good as "it runs all the time", so it's said.
  const assumed = (task.limits || []).some((l) => l.basis?.kind === "continuous" && l.next_due === task.next_due);
  const basis = assumed ? "if it runs 24 hours a day: no duty is set" : dueBasisText(task);
  const late = task.overdue && !plan ? " (overdue)" : "";
  return task.next_due ? `next ${word} ${dayText(task.next_due)}${late}${basis ? `, ${basis}` : ""}` : "";
}

// The last work order that did a task (the server's last_work), after its link: "did it on 6 Feb 2026 and found
// a problem.". Not "last done": that date moves when the item is replaced.
export const lastWorkDone = (work) => `did it on ${dayText(work.on)}${work.problem ? " and found a problem" : ""}.`;

// What it came to, the whole work order's: "The visit took 2 h and cost $200 for its 2 tasks.", or "". Hours at
// a rate this person isn't shown (the server's private_rates) aren't in the cost, and it says so.
export function lastWorkCost(work) {
  const came = [work.hours ? `took ${formatDecimals(work.hours, { max: 1 })} h` : "", work.cost != null ? `cost ${money(work.cost)}` : ""].filter(Boolean);
  if (!came.length) return "";
  return `${work.tasks > 1 ? "The visit" : "It"} ${came.join(" and ")}${work.tasks > 1 ? ` for its ${work.tasks} tasks` : ""}${work.cost != null && work.private_rates ? ", without its hours at a private rate" : ""}.`;
}

// Whether a task takes a start date: one by the calendar (a task by use falls due on its counter).
const CALENDAR = new Set(["days", "weeks", "months", "years"]);
export function takesStart(task) {
  if (!task) return false;
  return CALENDAR.has(task.unit) || CALENDAR.has(task.also_unit);
}

// Why a typed start date can't be kept ("" when it can; empty is fine: no date).
export function startWhy(value) {
  const v = String(value || "").trim();
  if (!v) return "";
  if (!/^\d{4}-\d{2}-\d{2}$/.test(v) || Number.isNaN(new Date(`${v}T00:00:00`).getTime())) {
    return "Enter a date, like 2027-10-01.";
  }
  return "";
}

// The body that sets it ({start: "2027-10-01"}), or clears it ({start: null}: back to one
// interval from when it was last done, or made).
export function startBody(value) {
  const v = String(value || "").trim();
  return { start: v || null };
}

// The task a save just made: in the read after it (its tasks), not among the ids before,
// by name when several are new. null when none is.
export function madeTask(beforeIds, after, name = "") {
  const before = new Set(beforeIds || []);
  const fresh = [...(after?.tasks || []), ...(after?.decision?.tasks || [])].filter((t) => t?.id && !before.has(t.id));
  if (!fresh.length) return null;
  const wanted = String(name || "").trim().toLowerCase();
  return fresh.find((t) => String(t.name || "").trim().toLowerCase() === wanted) || fresh[0];
}
