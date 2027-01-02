// The Explorer's row menu on the Summary tab (right-click a row, its ⋯
// button, or Shift+F10): changing the tree itself. New position (or location)
// inside, New failure report… (a position: a report sits at a position),
// Add a backup… (a position: copies beside it and the redundancy set they make with it),
// Rename, Move to…, Export this branch… (to Excel) and Delete…, beside Focus › and Pin this branch. The RCM
// tab's rows keep their own menu (explorerRcm.js rowActions).
//
// On every other tab a row's menu starts with what that tab keeps under it
// (Derryn, 10 Nov 2026: "The relevant 'add' should be the top item"): New
// position inside is first on the Summary tab only. Elsewhere the tab's adds
// come first, then a line, then these items (addsFirst, tabMenu): Failure
// reports puts New failure report… first; the LSA tab Package the tasks here…
// (lsaLead: the drafts open in the panel beside the tree); Measurements its
// five adds (explorerMeasurements.js measAddActions); RCM, FME(C)A, Modelling
// and Missions build their own menus (explorerRcm.js, explorerFmea.js,
// explorerModels.js, explorerMissions.js). Where a tab has nothing of its own
// for a row (a design's row on the LSA tab: a design has no packages; a place
// on Failure reports), the changes to the tree go last, after Focus and Pin
// this branch (tabMenu).
//
// A position can be renamed, moved (PATCH parent_id) and deleted; a location
// renamed, moved and deleted; an item renamed (never deleted from the tree:
// a delete keeps every item, and items are retired on the Items pages).
// Delete… is never greyed for what's inside (a delete takes everything below
// it, items kept, and Undo brings it back: treeDelete.js); only a team that's
// view only greys the changes, with the reason.
//
// Pure functions (no React), tested in treeRowMenu.test.js.

import { explorerCmms } from "./explorerTabs.js";

const write = (item, blocked) => (blocked ? { ...item, disabled: true, reason: blocked } : item);

// Why a team's workspace can't be changed by this user (null: it can). The
// same words as the "View only" chip in the top bar.
export function viewOnlyReason(team) {
  if (!team) return null;
  if (team.frozen) return `View only: this team is read-only until ${team.role === "owner" ? "you have" : "its owner has"} Pro.`;
  if (team.can_edit === false) return "View only: editing this team needs a Pro plan.";
  return null;
}

// What a row's menu offers on the Summary tab, in this arrangement (mode):
// [{id, label, danger?, disabled?, reason?}]. `viewOnly`: the reason the
// workspace can't be changed (every change greyed), else null. Pin this
// branch is added by the page.
const DELETE = { id: "tree-delete", label: "Delete…", danger: true };
export const POS_HERE = { id: "pos-here", label: "New position here" };
export const BACKUP = { id: "tree-backup", label: "Add a backup…" };
export const TREE_EXPORT = { id: "tree-export", label: "Export this branch…" };
// QR labels for it and everything inside it, ticked to start with (MaintenanceLabels.jsx).
export const TREE_LABELS = { id: "tree-labels", label: "Print labels…" };
export function summaryActions(r, { mode, viewOnly = null } = {}) {
  if (!r) return [];
  const out = [];
  if (r.type === "pos") {
    out.push(write({ id: "tree-new", label: "New position inside" }, viewOnly));
    // Copies beside it that back it up, saved as a redundancy set with it (BackupPane.jsx).
    out.push(write(BACKUP, viewOnly || (r.ref.carried_by ? "It sits on an item: add the backup on the item's product." : null)));
    out.push(write({ id: "report-new", label: "New failure report…", add: true }, viewOnly));
    // Something that happened there (a storm, a lightning strike): tasks triggered by it raise their work.
    out.push(write({ id: "event-log", label: "Log an event…" }, viewOnly));
    // What's fitted (#989): Replace… (a renewal) where an item is fitted, else Fit an item…; its form
    // opens in the Summary panel (Remove… is there too). Not where an item carries the position.
    if (!r.ref.carried_by) out.push(write({ id: "fit-change", label: r.ref.item ? "Replace…" : "Fit an item…" }, viewOnly));
    out.push(write({ id: "tree-rename", label: "Rename…" }, viewOnly));
    // Its place in the positions tree (in Locations, a position's place is
    // where it is, set on its own page).
    if (mode === "positions" || mode === "flat") {
      out.push(write({ id: "tree-move", label: "Move to…" },
        viewOnly || (r.ref.carried_by ? "It sits on an item and moves with it: fit the item elsewhere to move it." : null)));
    }
    // To Excel (TreeSheetPane): reading, so never greyed for a view-only team. Not a position
    // an item carries (it goes with its item's tree).
    if (!r.ref.carried_by) out.push(TREE_EXPORT);
    out.push(TREE_LABELS);
    out.push(write(DELETE, viewOnly));
  } else if (r.type === "loc") {
    // A place you look after holds positions (Derryn, 12 Nov 2026: "New asset" makes a place that
    // can hold equipment): New position here, the position at this place. Not on a product's
    // layout or a place an item carries (products.js designActions takes it off a design's).
    if (!r.ref?.design_of && !r.ref?.carried_by) out.push(write(POS_HERE, viewOnly));
    out.push(write({ id: "tree-new", label: "New location inside" }, viewOnly));
    out.push(write({ id: "tree-rename", label: "Rename…" }, viewOnly));
    out.push(write({ id: "tree-move", label: "Move to…" }, viewOnly));
    if (!r.ref?.design_of) out.push(TREE_LABELS);
    out.push(write(DELETE, viewOnly));
  } else if (r.type === "item") {
    out.push(write({ id: "tree-rename", label: "Rename…" }, viewOnly));
    out.push(TREE_LABELS);
  }
  // With the tree and failure reports alone (explorerTabs.js explorerCmms): no event log, the rest of
  // Maintenance's. Export comes with the tree (22 Dec 2026).
  return explorerCmms() ? out : out.filter((a) => !CMMS_ACTIONS.has(a.id));
}
const CMMS_ACTIONS = new Set(["event-log"]);

// A tab's own adds first, then a line, then the rest (the rest alone with no adds).
export function addsFirst(adds, rest) {
  return adds?.length ? [...adds, { separator: true }, ...rest] : rest;
}
// What a tab puts first on the Summary menu's rows (the tabs drawn as the plain
// tree, not a tree-table): ids, in order.
export const TAB_LEADS = { reports: ["report-new"] };

// The LSA tab's own for a row: Package the tasks here… (drafts packages from
// the tasks there and below in no package; they open in the panel beside the
// tree, never a dialog). A position or a place only, and never a design's (a
// design's tasks are packaged on the items built from it).
export const LSA_PACKAGE = { id: "lsa-package", label: "Package the tasks here…" };
export function lsaLead(r, { design = false, viewOnly = null } = {}) {
  if (!r || design || (r.type !== "pos" && r.type !== "loc")) return [];
  return [write(LSA_PACKAGE, viewOnly)];
}

// The Maintenance tab's own for a row: Add task… (it opens in the panel beside the tree,
// never a dialog). A position or a place.
export const MAINT_ADD_TASK = { id: "maint-add-task", label: "Add task…" };
// A failure mode's response, added on the Maintenance tab (a position's failure mode, picked in the
// form): in the tab's ⋯ menu for the position picked (a row's menu has no room: ten items a level).
export const MAINT_ADD_RESPONSE = { id: "maint-add-response", label: "Add response if it fails…", title: "What's done when one of its failure modes fails" };
export const MAINT_ADD_FOLLOW_ON = { id: "maint-add-follow-on", label: "Add follow-on…", title: "What's done when an inspection finds one of its failure modes" };
export function maintenanceResponses(r, { viewOnly = null } = {}) {
  if (!r || r.type !== "pos") return [];
  return [write(MAINT_ADD_RESPONSE, viewOnly), write(MAINT_ADD_FOLLOW_ON, viewOnly)];
}

// The plan a position has already (a spreadsheet, one task per row), imported onto it as tasks:
// the Maintenance tab's, as the RCM tab's Import worksheet… is the FMEA / RCM worksheet's.
export const MAINT_IMPORT_PLAN = { id: "maint-import-plan", label: "Import maintenance plan…", title: "Add the tasks of a plan you have (Excel or CSV, one task per row)" };
// A position's (a location holds no tasks of its own to import onto). After Package the tasks…:
// Add task… and Open in › stay at the top of the menu, and this folds under More › with it
// (ten items a level; Open in › folded would lose its own submenu).
export function maintenanceImport(r, { viewOnly = null } = {}) {
  return r?.type === "pos" ? [write(MAINT_IMPORT_PLAN, viewOnly)] : [];
}
export function maintenanceLead(r, { viewOnly = null } = {}) {
  if (!r || (r.type !== "pos" && r.type !== "loc")) return [];
  return [write(MAINT_ADD_TASK, viewOnly)];
}

// The menu with Pin this branch (or Show whole tree) added: after the
// changes, before Delete.
export function withPin(items, pin) {
  const at = items.findIndex((i) => i.danger);
  if (at < 0) return [...items, ...pin];
  return [...items.slice(0, at), ...pin, ...items.slice(at)];
}

// The tree's quiet last row ("+ New position inside …") follows the same rule
// as the row menu: adding to the tree belongs to the Summary tab. On every
// other tab the tree ends at its last row.
export const showsAddRow = (tab) => !tab || tab === "summary";

// A row's menu on a tab drawn as the plain tree. `items`: the Summary menu
// (summaryActions); `lead`: what the tab itself offers for the row (lsaLead);
// `pin`: Focus and Pin this branch.
//   Summary: the changes to the tree, Focus and Pin before Delete….
//   A tab with something of its own for the row: that first, a line, then the
//   Summary menu.
//   A tab with nothing of its own for it: New … inside, Rename…, Move to… and
//   Delete… go last, after Focus and Pin (they change the tree, not what the
//   tab shows), so the tab never opens on New position inside.
const TREE_CHANGES = ["pos-here", "tree-new", "tree-backup", "tree-rename", "tree-move", "tree-delete"];
export function tabMenu(tab, items, { lead = [], pin = [] } = {}) {
  if (!tab || tab === "summary") return withPin(items, pin);
  const ids = TAB_LEADS[tab] || [];
  const first = [...lead, ...items.filter((i) => ids.includes(i.id))];
  const rest = items.filter((i) => !ids.includes(i.id));
  if (first.length) return withPin(addsFirst(first, rest), pin);
  const tree = rest.filter((i) => TREE_CHANGES.includes(i.id));
  const before = [...rest.filter((i) => !TREE_CHANGES.includes(i.id)), ...pin];
  return before.length && tree.length ? [...before, { separator: true }, ...tree] : [...before, ...tree];
}

// A row's Focus (closes the rest of the tree, opens this row so far). The same
// words on every tab and in every tree-table (Summary, RCM, FME(C)A,
// Maintenance tasks, Measurements, Models with its missions), in two sections
// with a small label over each (menuStandard.js focusMenu draws them):
//   What  — the kinds of row the tab's table shows that are inside this row
//           (`kinds`, treeIsolate.focusKinds): "Focus tasks", "Focus packages"
//           (Maintenance); "Focus functions", "Focus failure modes", "Focus
//           tasks" (RCM); … Each opens the way down to those rows and leaves
//           them closed (id isolate-kind:<kind>). A tab with no kinds (Summary,
//           Operations) has "Focus here": everything in it opened (isolate:all).
//   Depth — "1 level" … as deep as the row goes (`levels`, treeIsolate.levelsBelow;
//           1–3 when that isn't known, 5 at most) (isolate:1, :2, …).
// A row with nothing inside it has just "Focus here" (it closes the rest;
// there's nothing to open). While a focus is on (`focused`: the tree has one),
// "Clear focus" follows them: what was open before the focus, back again.
// `can`: whether this row can be focused (treeIsolate.canIsolate).
export const FOCUS_HERE = "Focus here";
export const CLEAR_FOCUS = { id: "focus-clear", label: "Clear focus" };
// `noun`: what the open tab's table shows ("tasks", "failure modes", "measurements", "models",
// "missions"): "Focus here" reads "Focus tasks" where the tab has no `kinds` for the row.
export function focusNoun(tab, { tasks = false } = {}) {
  if (tab === "maintenance") return tasks ? "tasks" : "";
  return { rcm: "failure modes", fmea: "failure modes", measurements: "measurements", models: "models", missions: "missions" }[tab] || "";
}
export function isolateItems(r, { can, levels = 0, focused = false, noun = "", kinds = [] } = {}) {
  const here = noun ? `Focus ${noun}` : FOCUS_HERE;
  if (!r || !can) return focused ? [CLEAR_FOCUS] : [];
  const clear = focused ? [CLEAR_FOCUS] : [];
  if (!r.kids?.length) return [{ id: "isolate:1", label: here }, ...clear];
  const what = kinds?.length
    ? kinds.map((k) => ({ id: `isolate-kind:${k.id}`, label: `Focus ${k.label}`, section: "what" }))
    : [{ id: "isolate:all", label: here, section: "what" }];
  const most = levels > 0 ? Math.min(levels, 5) : 3;
  const depth = Array.from({ length: most }, (_, i) => ({ id: `isolate:${i + 1}`, label: i ? `${i + 1} levels` : "1 level", section: "depth" }));
  return [...what, ...depth, ...clear];
}

// How many live positions sit directly inside each position (the tree's rows).
export function liveKids(positions) {
  const n = new Map();
  for (const p of positions || []) if (p.parent_id) n.set(p.parent_id, (n.get(p.parent_id) || 0) + 1);
  return n;
}

// Where a position or location can move to: every one of its kind, depth
// first, A to Z, but never itself nor anything inside it (the server refuses
// a thing inside itself). [{id, name, depth}]; the current parent stays in
// the list (picking it changes nothing).
export function moveTargets(things, id) {
  const kids = new Map();
  const byId = new Map((things || []).map((t) => [t.id, t]));
  for (const t of things || []) {
    const k = t.parent_id && byId.has(t.parent_id) ? t.parent_id : null;
    if (!kids.has(k)) kids.set(k, []);
    kids.get(k).push(t);
  }
  const collator = new Intl.Collator("en", { numeric: true, sensitivity: "base" });
  for (const list of kids.values()) list.sort((a, b) => collator.compare(a.name || "", b.name || ""));
  const out = [];
  const stack = [...(kids.get(null) || [])].reverse().map((t) => [t, 0]);
  while (stack.length) {
    const [t, depth] = stack.pop();
    if (t.id === id) continue; // itself and everything inside it
    out.push({ id: t.id, name: t.name || "(no name)", depth });
    for (const c of [...(kids.get(t.id) || [])].reverse()) stack.push([c, depth + 1]);
  }
  return out;
}

// One asset open in the Explorer (?root=, never a product's design): its top row's menu has Merge into
// another asset… (Derryn, 14 Nov 2026: the way to see two assets together is to make one part of the
// other), and every row inside it Make this its own asset… (the way back). Both go after Move to… (or
// before Export this branch… and Delete… where there's no Move to…). `items`: summaryActions' list.
export const ASSET_MERGE = { id: "asset-merge", label: "Merge into another asset…" };
export const ASSET_SEPARATE = { id: "asset-separate", label: "Make this its own asset…" };
export function withAssetMoves(items, r, { root = null, viewOnly = null } = {}) {
  if (!root || !r || (r.type !== "pos" && r.type !== "loc")) return items;
  if (r.type === "pos" && r.ref?.carried_by) return items; // it goes with its item
  const add = write(r.key === root ? ASSET_MERGE : ASSET_SEPARATE, viewOnly);
  const out = [...items];
  const move = out.findIndex((it) => it.id === "tree-move");
  const at = move >= 0 ? move + 1 : out.findIndex((it) => it.id === "tree-export" || it.id === "tree-delete");
  out.splice(at >= 0 ? at : out.length, 0, add);
  return out;
}
