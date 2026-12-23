// How late a work package's visit is, in the measure its window is kept in: hours, for one on its hour
// meter ("10 h": a reading is 10 h past the 550 h it had until), else days ("3 days"). The visit is an
// open work order's, or one that has passed with no work order yet (a package's owed_visit).
import { formatDate } from "./dates.js";
import { formatDecimals } from "./format.js";
import { visitHeldOn } from "./visitMoves.js";

// "10 h", "3 days", "" (not late). `days`: the count to use for one that goes by dates.
export function lateBy(visit, days = visit?.days_late) {
  const over = Number(visit?.by_meter?.over);
  if (over > 0) return `${formatDecimals(over)} h`;
  return days > 0 ? `${days} day${days === 1 ? "" : "s"}` : "";
}

// How many visits it stands for, when more than one has passed: "3 visits missed".
export const missedText = (visit) => (visit?.late && visit.visits_missed > 1 ? `${visit.visits_missed} visits missed` : "");

// The visit a top package is late for, or null: its open work order's, else the one still to do.
export function lateVisit(pkg) {
  const visit = pkg?.open_work_order || pkg?.owed_visit;
  return visit?.late ? visit : null;
}

// A task whose package's visit has passed with no work order, on its own panel, or "": "Its package's visit
// of 10 Sep 2026 is still to do: 66 days late, 3 visits missed."
export function stillToDoText(task) {
  const visit = task?.package?.owed_visit;
  if (!visit || task.left_off) return "";
  const by = visit.late && lateBy(visit);
  const more = [by && `${by} late`, missedText(visit)].filter(Boolean).join(", ");
  return `Its package's visit of ${formatDate(visitHeldOn(visit))} is still to do${more ? `: ${more}` : ""}.`;
}

// The earliest visit still to do among a package's tasks (each says its own), or null.
export function owedOf(tasks = []) {
  return tasks.map((t) => t.package?.owed_visit).filter(Boolean)
    .sort((a, b) => a.visit_on.localeCompare(b.visit_on))[0] || null;
}
