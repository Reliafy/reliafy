// Working days and holidays (backend/maintenance/working_days.py): the workspace's, or a place's own.
// The words, and the form's checks and request. Pure functions, tested in workingDays.test.js.
import { movesText } from "./visitMoves.js";

export const WEEK = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const plural = (n, one) => `${n} ${n === 1 ? one : `${one}s`}`;

// "Monday to Friday", "Every day", "Monday, Wednesday and Friday".
export function daysText(days = []) {
  const at = WEEK.map((d, i) => (days.includes(d) ? i : -1)).filter((i) => i >= 0);
  if (at.length === 7) return "Every day";
  if (at.length > 2 && at.at(-1) - at[0] === at.length - 1) return `${WEEK[at[0]]} to ${WEEK[at.at(-1)]}`;
  const names = at.map((i) => WEEK[i]);
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0] || "No days";
}

// "Monday to Friday, 3 holidays. A visit on another day moves to the working day after."
export function workingDaysText(view) {
  if (!view?.from) return "Every day is a working day, so no visit moves.";
  const holidays = view.holidays.length ? `, ${plural(view.holidays.length, "holiday")}` : "";
  return `${daysText(view.days)}${holidays}. A visit on another day ${movesText(view.moves)}.`;
}

// Whose days a place uses when it has none of its own: "Uses the workspace's: Monday to Friday…".
export function takenText(view) {
  if (!view.from) return workingDaysText(view);
  return `Uses ${view.from.kind === "location" ? `${view.from.name}'s` : "the workspace's"}: ${workingDaysText(view)}`;
}

export const workingDaysForm = (view) => ({
  days: [...view.days], moves: view.moves,
  holidays: view.holidays.map((h) => ({ from: h.from, to: h.to === h.from ? "" : h.to, name: h.name || "" })),
});
export const newHoliday = () => ({ from: "", to: "", name: "" });

// A holiday's own fault, shown by it, or null.
export const holidayProblem = (h) => (!h.from ? "Give its date, or remove it."
  : h.to && h.to < h.from ? "Its last day comes after its first." : null);

export function workingDaysProblem(form) {
  if (!form.days.length) return "Pick at least one working day.";
  return form.holidays.some(holidayProblem) ? "Check the holidays' dates." : null;
}

export const workingDaysBody = (form, locationId = null) => ({
  days: WEEK.filter((d) => form.days.includes(d)), moves: form.moves,
  holidays: form.holidays.map((h) => ({ from: h.from, to: h.to || h.from, name: h.name.trim() })),
  ...(locationId ? { location_id: locationId } : {}),
});
