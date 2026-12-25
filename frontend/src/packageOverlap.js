// "When visits meet" on a work package's page (PackageOverlap.jsx): how a top package's visits
// meet other top packages on the same asset (PUT packages/{id}/overlap; read as the package's
// `overlap`), and its next visits as the links leave them (the strategy read's `visits`; visitsMeet.js has the
// words). Nothing here works out dates.
//
// The rows that change this package's visits are edited here: Covered by (stored as the other
// package's `covers`, so saving writes that package), Joins and Needs (its own lists). The other
// direction (Covers, Joined by, Needed by) is shown read-only, each name a link to the package
// whose pane edits it, so each link has one place to edit.

import { formatDate } from "./dates.js";
import { metRows } from "./visitsMeet.js";

// The rows edited on this package's page, in the order shown, with what each does.
export const EDIT_ROWS = [
  { key: "covered_by", label: "Covered by", help: "Not held when one of these falls in that time." },
  { key: "joins", label: "Joins", help: "Done at its visit when one falls in that time." },
  { key: "needs", label: "Needs", help: "Only ever done at its visits." },
];

// The other direction, read-only (each edited on the other package's page).
export const READ_ROWS = [
  { key: "covers", label: "Covers" },
  { key: "joined_by", label: "Joined by" },
  { key: "needed_by", label: "Needed by" },
];

export const CLOCK_OPTIONS = [
  { value: "restart", label: "Count again from that visit" },
  { value: "keep", label: "Keep its own dates" },
];

const LISTS = ["covers", "joins", "needs", "covered_by", "joined_by", "needed_by"];
const ids = (refs) => (refs || []).map((r) => r.id);
const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

// Anything set, either way: the section opens on its own when there is.
export function hasSetting(ov) {
  if (!ov) return false;
  return LISTS.some((k) => (ov[k] || []).length > 0) || Number(ov.early_days) > 0 || ov.when_covered != null;
}

// A linked package's name ("Missing package" when it's gone) and its status in words
// (null when it's active), with the chip's tone: the word carries it, colour only adds.
export function refName(ref) {
  return ref?.name || "Missing package";
}
export function refStatus(ref) {
  const s = ref?.status;
  if (s === "paused") return { word: "paused", tone: "warning" };
  if (s === "retired") return { word: "retired", tone: "danger" };
  if (s === "missing") return { word: "missing", tone: "danger" };
  return null;
}

// What's set, in a few words, said on the section's line while it's folded.
export function foldedSummary(pkg) {
  if (pkg?.parent) return `Set on ${pkg.parent.name}`;
  const ov = pkg?.overlap;
  if (!ov) return "";
  const names = (refs) => refs.map(refName).join(", ");
  const parts = [];
  for (const { key, label } of [...EDIT_ROWS, ...READ_ROWS]) {
    if ((ov[key] || []).length) parts.push(`${label} ${names(ov[key])}`);
  }
  if (Number(ov.early_days) > 0) parts.push(`${plural(Number(ov.early_days), "day")} early`);
  if (ov.when_covered === "restart") parts.push("counts again");
  if (ov.when_covered === "keep") parts.push("keeps its own dates");
  return parts.join(" · ");
}

// The late side of the window: its on-time window (tolerance), set in Edit. A window in hours
// isn't counted in days, so it says so rather than showing 0 as if set.
export function lateText(pkg) {
  const late = Number(pkg?.overlap?.late_days) || 0;
  return `${plural(late, "day")} late`;
}
export function lateNote(pkg) {
  const tol = pkg?.tolerance;
  if (tol?.amount && tol.unit === "hours") return `Its on-time window is ${plural(Number(tol.amount), "hour")}, which isn't counted in days here.`;
  return "";
}

// The early side as typed: a whole number of days from 0 to 366, or why not.
export function earlyProblem(text) {
  const t = String(text ?? "").trim();
  const n = Number(t);
  if (t === "" || !Number.isInteger(n) || n < 0 || n > 366) return "Enter a whole number of days from 0 to 366.";
  return null;
}

// The line under "After that": by its timing (nothing chosen) says what its timing gives.
export function clockHelp(pkg) {
  const ov = pkg?.overlap;
  if (!ov) return "";
  if (ov.when_covered) return "What its own dates do after a visit of it is covered or moved.";
  if (pkg.cadence?.unit === "hours") return "By its timing: by operating hours, it counts again.";
  if (pkg.timing === "from_last_visit") return "By its timing: counted from the day it was done, it counts again.";
  return "By its timing: the plan's dates stay.";
}

// The packages a row can add: the asset's other live top packages not already in that row. Its
// own lists (covers, joins, needs) take a package in one of them only, so Joins and Needs leave
// out what's in any of the three.
const OWN = ["covers", "joins", "needs"];
export function choicesFor(strategy, pkg, rowKey) {
  const rows = OWN.includes(rowKey) ? OWN : [rowKey];
  const taken = new Set(rows.flatMap((k) => ids(pkg?.overlap?.[k])));
  return (strategy?.packages || [])
    .filter((p) => p.id !== pkg.id && !taken.has(p.id))
    .map((p) => ({ value: p.id, label: p.name, hint: [p.cadence?.text, p.status === "active" ? null : p.status].filter(Boolean).join(" · ") }));
}

// The other packages on the asset (none: the empty state).
export function othersOnAsset(strategy, pkg) {
  return (strategy?.packages || []).filter((p) => p.id !== pkg.id);
}

// The next visits to show under the links: the package's own, once a link covers or moves them, from the asset's
// strategy read, which is read again after each change. [] when nothing does.
const VISITS_SHOWN = 6;
export function linkedVisits(strategy, pkg) {
  const own = (strategy?.packages || []).find((p) => p.id === pkg.id);
  return own && EDIT_ROWS.some(({ key }) => (own.overlap?.[key] || []).length) ? metRows(own.visits, VISITS_SHOWN) : [];
}

// What a link of this package's won't do: visits held all the same, as a task on them has a limit with no room to
// spare. On its own page, and on that of the package that covers it.
export function linkWarnings(strategy, pkg) {
  const name = (id) => (strategy?.packages || []).find((p) => p.id === id)?.name;
  return (strategy?.flags || []).filter((f) => f.kind === "limit_no_room" && (f.package === pkg.id || f.covers === pkg.id))
    .map((f) => `${f.package === pkg.id ? "" : `${name(f.package)}, `}${formatDate(f.due)}: ${f.text[0].toLowerCase()}${f.text.slice(1)}.`);
}

// The PUT body for one of this package's own lists (joins, needs) with `id` added or taken off:
// the whole list, as the API replaces it.
export function ownListBody(pkg, key, id, add) {
  const now = ids(pkg?.overlap?.[key]);
  return { [key]: add ? [...new Set([...now, id])] : now.filter((x) => x !== id) };
}

// Covered by is stored on the other package (its covers): the PUT body for that package, from its
// own read, with this package added or taken off.
export function coveredByBody(other, pkgId, add) {
  const now = ids(other?.overlap?.covers);
  return { covers: add ? [...new Set([...now, pkgId])] : now.filter((x) => x !== pkgId) };
}
