// What becomes of a package's visits where they meet another's on the same asset (the server works it out:
// backend/maintenance/visits_meet.py): the words for one that's covered, or done with another's. Shared by the
// package's page, "When visits meet" and the Explorer's strategy view. Pure functions, tested beside this file.
import { formatDate } from "./dates.js";

const day = (iso) => formatDate(iso) || "";
const either = (refs) => refs.map((r) => r.name || "a package that's gone").join(" or ");

// A visit covered by another package's: "covered by Annual overhaul on 2 Nov 2027". `by`: {name, on}; `due`: its own date.
export const coveredText = (by, due = null) => `covered by ${by.name} ${by.on === due ? "that day" : `on ${day(by.on)}`}`;

// Why one stays on its own date though it's linked to another's: what it needs has none in time, or covering it
// would take one of its tasks past a limit. "" when neither.
export function keptText(v) {
  if (v?.none_in_time?.length) return `on its own date: ${either(v.none_in_time)} has no visit before it's due`;
  return v?.kept_for?.text ? v.kept_for.text[0].toLowerCase() + v.kept_for.text.slice(1) : "";
}

// What becomes of one of the strategy read's visits ({due, on, how, with, none_in_time, kept_for}): "" for one that's
// simply held on its date.
export function metText(v) {
  if (v.how === "covered") return coveredText({ name: v.with.name, on: v.on }, v.due);
  if (v.with) return `done with ${v.with.name} ${v.on === v.due ? "that day" : `on ${day(v.on)}`}`;
  return keptText(v);
}

// The jobs raised with a package's visit, as they're done at the same stop: ", and #13 Oil change with it", or "".
export const withItText = (raised) => (raised?.with_it?.length ? `, and ${raised.with_it.map((w) => `#${w.number} ${w.title}`).join(", ")} with it` : "");

// A list of them, a line each: [{key, due, held, text}].
export const metRows = (visits, most = Infinity) => (visits || []).slice(0, most).map((v) => ({
  key: `${v.due}:${v.number}`, due: v.due, held: v.how !== "covered", text: metText(v),
}));

// A package's next visits with the covered ones among them, by their own dates (the page's next_visits and
// covered_visits). A covered one has `covered`.
export function withCovered(pkg) {
  const own = (v) => v.visit?.original_due || v.on || "9999";
  return [...(pkg?.next_visits || []), ...(pkg?.covered_visits || [])]
    .map((v, i) => [v, i]).sort(([a, i], [b, j]) => (own(a) < own(b) ? -1 : own(a) > own(b) ? 1 : i - j)).map(([v]) => v);
}
