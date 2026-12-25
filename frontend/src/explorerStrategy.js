// The Explorer's Maintenance › Strategy view (ExplorerStrategy.jsx): the packages on the asset a
// position is in, longest interval first, each with how often it comes, its window and how its
// visits meet the others' (the strategy read: GET /api/maintenance/packages/strategy). Pure
// functions, tested in explorerStrategy.test.js. The visits come with the read, each held, covered or
// done with another's; nothing here works any out.
import { metRows } from "./visitsMeet.js";

// The words for each kind of link, from the package's own side and from the other's.
export const LINK_WORDS = {
  covers: "covers",
  covered_by: "covered by",
  joins: "joins",
  joined_by: "joined by",
  needs: "needs",
  needed_by: "needed by",
};
const LINK_ORDER = ["covers", "covered_by", "joins", "joined_by", "needs", "needed_by"];

// What a package does when another's visit covers it or moves it there (its clock), in words.
export const CLOCK_WORDS = { restart: "counts again from it", keep: "keeps its dates" };

// A linked package's status in words, after its name (an active one says nothing).
export const STATUS_WORDS = { paused: "paused", retired: "retired", missing: "no longer exists" };

// The package's window: "on the day" with none either side, else "N d early, M d late".
export function windowText(overlap) {
  if (!overlap) return "—";
  const early = Number(overlap.early_days) || 0;
  const late = Number(overlap.late_days) || 0;
  if (!early && !late) return "on the day";
  return `${early} d early, ${late} d late`;
}

// A linked package as a line names it: {id, name, status, here} (`here`: it's one of this
// asset's live packages, so its name can open it). A missing one has no name.
function linked(ref, ids) {
  return {
    id: ref.id,
    name: ref.name || null,
    status: ref.status || "active",
    here: ids.has(ref.id) && ref.status !== "missing",
  };
}

// How a package's visits meet the others', one line per kind of link that has any:
// [{kind, words, packages: [{id, name, status, here}], clock}]. `clock` (words) goes on the
// covered by, joins and needs lines: what the package does when its visit is covered, or done at another's.
export function meetLines(pkg, ids = new Set()) {
  const o = pkg?.overlap;
  if (!o) return [];
  const out = [];
  for (const kind of LINK_ORDER) {
    const refs = o[kind] || [];
    if (!refs.length) continue;
    const moves = kind === "covered_by" || kind === "joins" || kind === "needs";
    out.push({
      kind, words: LINK_WORDS[kind], packages: refs.map((r) => linked(r, ids)),
      clock: moves ? CLOCK_WORDS[o.clock] || null : null,
    });
  }
  return out;
}

// A linked package's name for a note: its name, or what it is when it's gone.
function nameOf(id, pkg, packages) {
  const own = packages.find((p) => p.id === id);
  if (own) return own.name;
  for (const kind of ["covers", "joins", "needs"]) {
    const ref = (pkg?.overlap?.[kind] || []).find((r) => r.id === id);
    if (ref?.name) return ref.name;
  }
  return null;
}

// The read's flags as plain notes, by the package they belong to: {pkgId: [text]}. Facts, with
// what to do where there's something to do; never a judgement.
export function flagNotes(read) {
  const packages = read?.packages || [];
  const out = {};
  for (const f of read?.flags || []) {
    const pkg = packages.find((p) => p.id === f.package);
    const kind = f.covers ? "covers" : f.joins ? "joins" : "needs";
    const other = f.covers || f.joins || f.needs;
    const name = nameOf(other, pkg, packages);
    let text = null;
    if (f.kind === "same_day_only") {
      text = `Covers ${name} only when they fall on the same day: ${name} has no window. Set one on ${name}.`;
    } else if (f.kind === "needs_not_a_shutdown") {
      text = `${name} isn't set as a shutdown.`;
    } else if (f.kind === "linked_package_paused") {
      text = `${name} is paused.`;
    } else if (f.kind === "linked_package_retired") {
      text = `${name} is retired.`;
    } else if (f.kind === "linked_package_missing") {
      text = `A package it ${LINK_WORDS[kind]} no longer exists.`;
    } else if (f.kind === "linked_package_other_asset") {
      text = `${name || "A package it links to"} is on another asset.`;
    } else if (f.kind === "limit_no_room") {
      text = `${f.text}.`;
    }
    if (!text) continue;
    (out[f.package] ||= []).includes(text) || out[f.package].push(text);
  }
  return out;
}

// The visits listed for each package.
const ROWS_SHOWN = 4;

// The view's rows: each package with its window, its lines and its notes, in the read's order
// (longest interval first).
export function strategyRows(read) {
  const packages = read?.packages || [];
  const ids = new Set(packages.map((p) => p.id));
  const notes = flagNotes(read);
  return packages.map((p) => ({
    id: p.id,
    name: p.name,
    status: p.status || "active",
    shutdown: !!p.shutdown,
    every: p.cadence?.text || "—",
    window: windowText(p.overlap),
    lines: meetLines(p, ids),
    visits: metRows(p.visits, ROWS_SHOWN),
    notes: notes[p.id] || [],
  }));
}

// What the view shows for a row of the tree: "position" (the read, for row.key), "place" (a
// location: packages belong to an asset's positions, so an empty state saying so) or "none".
export function strategyScope(row) {
  if (row?.type === "pos") return "position";
  if (row?.type === "loc") return "place";
  return "none";
}

// The heading over the table: the asset the packages are on.
export function strategyHeading(read) {
  const name = read?.asset?.name;
  return name ? `Packages on ${name}` : "Packages on this asset";
}

// The line under it, when the row picked isn't the asset itself: whose packages these are.
export function strategySubtitle(read, row) {
  const asset = read?.asset;
  if (!asset || !row || asset.id === row.key) return null;
  return `${row.ref?.name || "This position"} is part of ${asset.name}: packages are set for the whole asset.`;
}
