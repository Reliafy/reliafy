// The tabs of the Explorer's detail panel (Assets › Explorer, and a product's
// page, the Explorer on its design): what the panel beside the tree can show
// for the row picked. Summary for every kind of row; RCM for a position (its
// functions, how they fail, the failure modes and their decisions, read from
// the asset tree itself); Failure reports for a position, a location or an
// item (what has failed there and below, and what was done about it); Parts
// and stock (the parts used and kept there and inside it); Classes (the
// classes used there and inside it, and the whole taxonomy); Measurements for
// a position, a location or an item (every measuring point there and inside
// it: the latest reading, its limits and state, read by hand or fed); Maintenance for a position
// or a location (every task there, from the RCM or added directly, with its cost each time); LSA for
// a position or a location (the logistic support analysis: every task there and
// inside it with what it needs to be done, and how the tasks are packaged into
// visits, LsaPanel; it was "Packages" until 9 Nov 2026, and ?tab=packages
// still opens it); Signals for a
// position or an item (sensor snapshots and their spectra); Models for a position (the
// models attached to it and to the positions inside it, a design's too, with the missions flown
// on them as rows under each); Condition
// monitoring for an item class (the tree by Classes: the class's positions with their risk now,
// ClassFleet; a class's first tab, so the one it opens on; Forecast and Spares beside it) and for a position on an asset, in
// every arrangement (that position's own risk now, PositionRisk: the same summary and charts a
// class shows for the member chosen; with positions below it, every position there and below with
// condition monitoring, its own first) and for a place (its positions', the same table). An item
// hasn't it: its risk is worked out at the position it's fitted to (its age and readings count from
// that fitment), and that position's row has the tab. A tab a kind doesn't have isn't shown (never
// greyed out).
//
// A product is a design, not an operated thing: its rows (a design's
// positions) have no maintenance done to them, so no Measurements, Signals or
// stock. They do have Failure reports (`designKinds`): not filed there, but the
// reports raised on the items built from the product, at the position that
// implements the row on each item and below it, rolled up to the design (the
// list takes a design position as its scope; a report is filed on a built item,
// picked by its serial). They keep RCM and FME(C)A (the design's maintenance programme is a
// design output; the assets built from it carry it out), the LSA (what each of
// the programme's tasks needs, also a design output; packaging tasks into
// visits happens on the built assets, so a design's LSA has no packaging:
// LsaPanel), Classes, and "Parts" (the parts list, with no stock). Its layout's rows (the product's design
// locations, on its page's Locations) are no place you look after either: no
// Failure reports, Signals, or Parts and stock; the Summary gives the design
// facts (what's placed there).
//
// Parts and stock and Classes are hidden for now (EXPLORER_PARTS_CLASSES_TABS
// below): their entries, bodies (TreeDetail) and old addresses (redirects.js)
// stay, so one switch brings them back. Signals is the same
// (EXPLORER_SIGNALS_TAB).
//
// Adding a tab is one entry here (id, label, the kinds of row that have it,
// `asset: true` when a design's rows don't, `designKinds` for the kinds of a
// design's rows that have it all the same, `titleBy` for a kind of row whose
// hover text differs) and its body in TreeDetail. The
// address names the tab (?tab=rcm, left out for Summary); the tab picked stays
// as you walk the tree, shown on every row of a kind that has it, Summary on
// the others. A class shows its one tab without the address naming it; walking
// on from it to a position keeps that tab (tabCarried).

import { classKey, classLabel } from "./positionClass.js";

// Derryn, 8 Nov 2026: hidden for now, may come back. Off, `tabsFor` leaves out
// Parts and stock and Classes on every row (an asset's, a product's design),
// so a `?tab=parts` or `?tab=classes` address shows Summary, and the old pages'
// redirects (redirects.js) land on the Explorer with no tab.
export const EXPLORER_PARTS_CLASSES_TABS = false;

// Derryn, 8 Nov 2026: hidden for now. Off, `tabsFor` leaves out Signals on
// every row (positions, items, a product's design), so `?tab=signals` shows
// Summary. Channels are rows of the Measurements tab instead, beside the
// hand-read points; a channel's spectrum, bands and settings open in full in
// that tab (&channel=, signals.js channelPath).
export const EXPLORER_SIGNALS_TAB = false;

// Derryn, 22 Nov 2026: "I also don't like the 'sub tabs' on the maintenance tab." The Maintenance
// tab is one tree-table (explorerTasks.js): the LSA tab's views went into it (a task's What it
// needs opens from the task; packages are rows at the meeting point of their tasks; the spares for
// the year and the forecast are Forecast rows under each task and package, and Forecast… on a
// level). Off, `tabsFor` leaves the LSA out and an old ?tab=lsa address opens Maintenance
// (maintenanceRedirect turns its ?package=, ?task= and ?mview= into the table's own).
export const EXPLORER_LSA_TAB = false;

// The asset tree and failure reports are open to every account (Derryn, 12 Dec 2026), and FME(C)A
// scoring (22 Dec 2026); the rest of Maintenance (tasks, packages, strategy, RCM, measurements,
// models, operations, stock) stays with the accounts allowed it. Without it, a row has Summary,
// FME(C)A and Failure reports alone, and the FME(C)A tab nothing of the RCM's. Set once the
// app knows (RolesProvider, from GET /api/maintenance/access); until then nothing is hidden, so an
// address naming another tab isn't turned to Summary before the answer.
let cmmsOn = true;
export const TREE_ONLY_TABS = new Set(["summary", "fmea", "reports"]);
export function setExplorerCmms(on) {
  cmmsOn = on !== false;
}
export function explorerCmms() {
  return cmmsOn;
}

const HIDDEN_WHEN_OFF = { parts: EXPLORER_PARTS_CLASSES_TABS, classes: EXPLORER_PARTS_CLASSES_TABS, signals: EXPLORER_SIGNALS_TAB, lsa: EXPLORER_LSA_TAB };
const offered = (t) => HIDDEN_WHEN_OFF[t.id] !== false;

export const TABS = [
  { id: "summary", label: "Summary", title: "What it is, where it is, its work and what's inside it", kinds: ["pos", "loc", "item", "group"] },
  // A place has them too: they open on the top position at that place (the
  // RCM is by position, so the tree arranges by positions).
  { id: "rcm", label: "RCM", title: "What this position (or the positions at this place) does, how it can fail, and the decision for each failure mode", kinds: ["pos", "loc"] },
  { id: "fmea", label: "FME(C)A", title: "The failure modes here as an FMEA worksheet: cause, effects, scores, action priority and criticality", kinds: ["pos", "loc"] },
  // Every maintenance task on the row (Derryn, 12 Nov 2026): from its RCM or added directly here,
  // with how often, its package, when it's next due and what it costs each time (the figure the
  // RCM reads), and every task on the positions below it at any depth: a tree-table, each level with its
  // roll-up and Forecast… (Derryn, 22 Nov 2026; explorerTasks.js, drawn by AssetExplorer). A design's rows have it too: their
  // programme (no due dates or packages: those belong to the built items). The LSA tab's table
  // A task opens beside the table; the tab's other views (Forecast) stay in the panel (LsaPanel).
  {
    id: "maintenance", label: "Maintenance", title: "Every maintenance task here and below, the packages they're done in, and the forecast of each: how often, when it's next due and what it costs",
    kinds: ["pos", "loc"],
  },
  // The packages on the asset a position is in (Derryn, 12 Dec 2026: "Strategy" beside "Tasks"):
  // how often each comes, its window and how its visits meet the others' (ExplorerStrategy.jsx,
  // explorerStrategy.js). Operators only, as the rest of Maintenance: panelTabsFor offers it only
  // with `operators`. A place has it too (an empty state: packages belong to an asset's positions).
  // Built assets only: a design's packages are made on the items built from it.
  {
    id: "strategy", label: "Maintenance strategy", title: "The packages on this asset: how often each comes, its window and how its visits meet the others'",
    kinds: ["pos", "loc"], asset: true, operators: true,
  },
  // How each position runs (Derryn, 23 Nov 2026: Operations is the record of what a real asset
  // does): its duty, its own or the one it takes from above ("from Site A"), other use, the
  // shutdowns and outages that take it off-line, and its time zone. Built assets only: a product's
  // design has no operations (its missions will carry their own calendars). explorerOperations.js.
  {
    id: "operations", label: "Operations", title: "How it runs: its duty (its own or from above), other use, planned shutdowns and outages, and its time zone",
    kinds: ["pos", "item"], asset: true,
  },
  // A design's positions have it too (designKinds): the reports on the items built from the
  // product, here and below; its design locations don't.
  {
    id: "reports", label: "Failure reports", title: "What has failed here and below, and what was done about it",
    designTitle: "What has failed here and below on the items built from this product, and what was done about it",
    kinds: ["pos", "loc", "item"], asset: true, designKinds: ["pos"],
  },
  {
    id: "parts", label: "Parts and stock", title: "The parts used here and inside it, and what's in stock where",
    designLabel: "Parts", designTitle: "The parts list: the parts used here and inside it", kinds: ["pos", "loc"],
    notDesignLoc: true,
  },
  { id: "classes", label: "Classes", title: "The classes used here and inside it, and every class in the register", kinds: ["pos", "loc"] },
  // The models on each position (Derryn, 9 Nov 2026): a design's positions carry them too
  // (a built item inherits its design's), so no `asset`. One tree-table (Derryn, 22 Nov 2026: "It
  // just needs to be modelling. A mission is a sub item on the tree to covariate and RBD models"):
  // position › model › mission › phase › covariates and node status rules (explorerModels.js,
  // explorerMissions.js nestMissions). It was two views, Life models and Missions, until then;
  // ?tab=missions opens this one (TAB_ALIASES).
  { id: "models", label: "Models", title: "The models on this position and the positions inside it, with the missions flown on them: what each says, where it came from and what uses it", kinds: ["pos"] },
  // Every mission here and below (Derryn, 23 Nov 2026: missions are the deliberate, saved "what
  // will happen"; step 3 of the missions plan): each under the position it lives on, with its
  // phases, their covariates and node status rules; a mission opens with its setup (start,
  // calendar, starting state) and its two answers. A design's positions have it too (their
  // missions carry their own calendar). The Models tab keeps them under their models for now.
  { id: "missions", label: "Missions", title: "The missions here and below: each one's phases, its start and calendar, the chance it completes and the failures to expect", kinds: ["pos"] },
  // An item class (a row of the tree by Classes) has this one tab and no Summary: its fleet. A
  // position on an asset has it too, in every arrangement: its own risk now (one id and one label,
  // so the tab stays picked from a class to a position and on to the next). Not a design's
  // positions: nothing is fitted or read there.
  {
    id: "condition", label: "Condition monitoring", title: "Each position of this class with its risk now, highest first",
    titleBy: {
      pos: "Risk now here and below: each position's chance of failing soon and its life left, from its item's age and readings",
      loc: "Risk now at this place: each position here with condition monitoring, its chance of failing soon and its life left",
    },
    // A place has it too (Derryn, 22 Nov 2026: the Explorer aggregates downwards): its positions'.
    kinds: ["cls", "pos", "loc"], asset: true,
  },
  // An item class's forecast and spares (the persona review, Nov 2026: neither could be reached
  // from a class). The forecast comes from each position class's fitted life model, counted at
  // this class's positions in the tree (so an asset opened shows its own alone); spares are stock
  // shared across the register, so their demand is the position class's. ClassForecastTab.jsx.
  {
    id: "forecast", label: "Forecast", title: "How many failures to expect at this class's positions, from their position classes' life models",
    kinds: ["cls"], asset: true,
  },
  {
    id: "spares", label: "Spares", title: "The spare parts this class's positions use: what's in stock and what the forecast says will be needed",
    kinds: ["cls"], asset: true,
  },
  { id: "measurements", label: "Measurements", title: "Every measuring point here and inside it: the latest reading, its limits and whether it's past them", kinds: ["pos", "loc", "item"], asset: true },
  {
    id: "lsa", label: "LSA", title: "Logistic support analysis: what each task needs to be done, and how the tasks are packaged into visits",
    designTitle: "Logistic support analysis: what each task in the design needs to be done", kinds: ["pos", "loc"],
  },
  { id: "signals", label: "Signals", title: "Vibration and other sensors that send snapshots: spectra, watch bands and how they change", kinds: ["pos", "item"], asset: true },
];
// The tabs on offer now (the hidden ones left out): the one search lists them as places to go.
export const OFFERED_TABS = TABS.filter(offered);
const BY_ID = new Map(OFFERED_TABS.map((t) => [t.id, t]));

// Assets' line when the Explorer was opened with no asset in its address (a search for one of its
// tabs): the tab asked for by name, and how to get to one that only an item class has. `carry`: the
// query it was opened with.
export function pickAssetText(carry) {
  const tab = BY_ID.get(new URLSearchParams(carry || "").get("tab"));
  const pick = "Pick an asset to open it in the Explorer";
  if (!tab || tab.id === "summary") return `${pick}. Each asset opens on its own.`;
  if (tab.kinds.includes("pos")) return `${pick}, on its ${tabPlace(tab.id)} tab.`;
  return `${pick}. ${tab.label} is a tab on an item class: arrange the asset by Classes and pick one.`
    + (tab.id === "spares" ? " To size spares from a saved life, use Forecasts." : "");
}
export const DEFAULT_TAB = "summary";

// Earlier tab ids and the tab they open now (Derryn, 9 Nov 2026: Packages became
// the LSA tab, packaging included).
// Missions became rows of the Models tab, under the model each is flown on (22 Nov 2026).
// Missions had been rows of the Models tab alone from 22 Nov 2026; ?tab=missions is its own tab again (23 Nov).
export const TAB_ALIASES = EXPLORER_LSA_TAB ? { packages: "lsa" } : { packages: "maintenance", lsa: "maintenance" };

// An old address of the Maintenance tab's inner views (?tab=lsa: What it needs, Packages, Spares;
// ?tab=maintenance&mview=forecast), as the one table opens the same thing: a package open
// (?package=) is its row's details (?mpkg=), a task's LSA (?task=) the task with What it needs
// (?mtask=&needs=1), and the forecast or the spares of the row picked its Forecast… (?forecast=).
// Null: the address is no old one. `tabKey`: "tab" (a product's page: "view").
export function maintenanceRedirect(params, { tabKey = "tab" } = {}) {
  const tab = params.get(tabKey);
  const mview = params.get("mview");
  if (EXPLORER_LSA_TAB || !(tab === "lsa" || tab === "packages" || (tab === "maintenance" && mview))) return null;
  const q = new URLSearchParams(params);
  q.set(tabKey, "maintenance");
  q.delete("mview");
  if (q.get("package")) {
    q.set("mpkg", q.get("package"));
    q.delete("package");
  }
  if (q.get("task")) {
    q.set("mtask", q.get("task"));
    q.set("needs", "1");
    q.delete("task");
  }
  q.delete("packaging");
  return q;
}

// The quick spares forecast in the left menu (Decisions › Forecasts › Spares forecast), started
// from a position (and one of its tasks) in the asset opened (`root`): it fills in what's recorded.
// The quick Spares forecast with a part's name and how many are fitted filled in: its life, lead time and stock
// are typed there.
export const partForecastLink = (part, units) => `/forecasts/spares?${new URLSearchParams({ part, units: String(units) })}`;

export function sparesForecastLink({ position = null, task = null, root = null } = {}) {
  const q = new URLSearchParams();
  if (task) q.set("from", `task:${task}`);
  else if (position) q.set("from", `position:${position}`);
  if (root) q.set("root", root);
  const text = q.toString();
  return `/forecasts/spares${text ? `?${text}` : ""}`;
}

// An old address of an Explorer forecast (Derryn, 23 Nov 2026: no forecasts in the Explorer):
// ?forecast=<position> (a level's Forecast…), ?mview=forecast or spares with a row picked, or a
// task's or package's Forecast row picked (?sel=MF:MT:<task>): the spares forecast, filled in
// from that position (or task) where it can be. Null: not one.
export function forecastRedirect(params, { tabKey = "tab" } = {}) {
  const mview = params.get("mview");
  const sel = params.get("sel") || "";
  const old = params.get("forecast") || ((mview === "forecast" || mview === "spares") && params.get(tabKey) === "maintenance" ? sel || "-" : null)
    || (sel.startsWith("MF:") ? sel : null);
  if (!old) return null;
  const root = params.get("root");
  if (old.startsWith("MF:MT:")) return sparesForecastLink({ task: old.slice(6), root });
  if (old.startsWith("MF:") || old === "-") return sparesForecastLink({ root });
  return sparesForecastLink({ position: old, root });
}

// The tab the address asks for, if it's one (else Summary).
export function tabParam(value) {
  const id = TAB_ALIASES[value] || value;
  return BY_ID.has(id) && (cmmsOn || TREE_ONLY_TABS.has(id)) ? id : DEFAULT_TAB;
}

// Is the row part of a product's design (its top position, marked `design`,
// a position inside it, marked `in_design` when the tree is scoped to the
// design: products.js scopeTree, or one of its design locations, `design_of`)?
export function isDesignRow(row) {
  if (row?.type === "loc") return !!(row.ref?.design_of || row.ref?.in_design);
  return row?.type === "pos" && !!(row.ref?.design || row.ref?.in_design);
}

// Is the row a product's top position (the product itself)?
export function isProductRow(row) {
  return row?.type === "pos" && !!row.ref?.design;
}

// The word over a picked row's name: what kind of row it is. A product's own
// row says "Product"; the positions of its design below it stay "Position".
export const ROW_KINDS = { pos: "Position", loc: "Location", item: "Item", cls: "Item class", group: "" };
export function rowKind(row) {
  if (row?.type === "loc" && isDesignRow(row)) return "Design location";
  return isProductRow(row) ? "Product" : ROW_KINDS[row?.type] || "";
}

// The tabs a row has (a design's rows with their own names where they differ).
export function tabsFor(row) {
  if (!row) return [];
  const design = isDesignRow(row);
  return TABS.filter((t) => offered(t) && (cmmsOn || TREE_ONLY_TABS.has(t.id)) && t.kinds.includes(row.type) && !(design && t.asset && !t.designKinds?.includes(row.type))
    && !(design && row.type === "loc" && t.notDesignLoc))
    .map((t) => (design && (t.designLabel || t.designTitle) ? { ...t, label: t.designLabel || t.label, title: t.designTitle || t.title } : t))
    .map((t) => (t.titleBy?.[row.type] ? { ...t, title: t.titleBy[row.type] } : t));
}

// The tab to show for a row: the one picked if the row has it, else Summary; a row with no
// Summary (an item class) shows its first tab, never a blank panel.
export function shownTab(wanted, row) {
  const tabs = tabsFor(row);
  if (tabs.some((t) => t.id === wanted)) return wanted;
  return tabs.length && !tabs.some((t) => t.id === DEFAULT_TAB) ? tabs[0].id : DEFAULT_TAB;
}

// Does the row's panel have a tab bar? With two tabs or more, and with one that isn't Summary
// (an item class's Condition monitoring): a row with Summary alone has none. That's only a group
// made for the arrangement ("No home yet", "No item class", "Elsewhere"): a position above a place's
// positions is a group in the tree but a position in the panel (assetTree.js panelRow), with
// every tab a position has.
export function hasTabBar(row) {
  const tabs = tabsFor(row);
  return tabs.length > 1 || (tabs.length === 1 && tabs[0].id !== DEFAULT_TAB);
}

// The tab an address opens on: the one it asks for (tabParam), except with an item class picked
// by Classes (?arrange=classes&sel=cls:…, the key assetTree.js classKey makes). A class has only
// its own tab, so a tab of the tree-tables in the address (RCM and the rest are by position)
// doesn't take the tree off the class: the class shows its Condition monitoring.
export function addressTab(value, { arrange = null, sel = null } = {}) {
  const tab = tabParam(value);
  if (arrange === "classes" && typeof sel === "string" && sel.startsWith("cls:")) return shownTab(tab, { type: "cls" });
  return tab;
}

// The tab to keep in the address when the tree's arrangement changes to `mode`: a tab only an
// item class has is left behind off Classes (the other arrangements have no class rows). None is
// today: Condition monitoring is a position's tab too, so it comes along, shown on the position
// picked there and Summary on any other row (shownTab).
export function tabForArrangement(tab, mode) {
  const only = BY_ID.get(tab)?.kinds;
  if (only && only.every((k) => k === "cls") && mode !== "classes") return DEFAULT_TAB;
  return tab;
}

// The tab to name in the address when the selection walks from the row `from` to the row `to`
// and the address names none (`named`: it does). A class shows its one tab without being asked
// for, so walking on from it to a row that has that tab keeps it: from a class's Condition
// monitoring to a position's, and on to the next position's. Null: nothing to add (the address
// names a tab already, which is the one picked; or the row walked to hasn't the class's tab).
export function tabCarried(from, to, { named = false } = {}) {
  if (named || !from || !to || from.type !== "cls" || to.type === "cls") return null;
  const shown = shownTab(DEFAULT_TAB, from);
  return shown !== DEFAULT_TAB && tabsFor(to).some((t) => t.id === shown) ? shown : null;
}

// Every row in a branch: the row's own key and everything inside it in the
// display tree, split by kind ({pos, loc, item}: Sets of keys). For the tabs
// that show a branch's parts and classes.
export function branchOf(display, key) {
  const out = { pos: new Set(), loc: new Set(), item: new Set() };
  if (!display?.rows?.has(key)) return out;
  const stack = [key];
  while (stack.length) {
    const r = display.rows.get(stack.pop());
    if (!r) continue;
    out[r.type]?.add(r.key);
    stack.push(...(r.kids || []));
  }
  return out;
}

// The parts at a branch: kept in stock at a location in it, or on the parts
// list of a position in it. A design's parts list has no stock (`design`).
export function partsInBranch(parts = [], branch, { design = false } = {}) {
  return parts.filter((pt) => (!design && (pt.stock || []).some((st) => branch.loc.has(st.location?.id)))
    || (pt.used_at || []).some((u) => branch.pos.has(u.position?.id)));
}

// The position classes used in a branch, with how many of its positions have
// each: [{position_class (as shown), class_key, here}], A–Z. A position built
// from a product's design counts under its design position (positionClass.js).
export function classesInBranch(display, branch) {
  const count = new Map();
  for (const k of branch.pos) {
    const ref = display.rows.get(k)?.ref;
    const key = classKey(ref);
    if (!key) continue;
    const got = count.get(key) || { position_class: classLabel(ref), class_key: key, here: 0 };
    got.here += 1;
    count.set(key, got);
  }
  return [...count.values()]
    .sort((a, b) => a.position_class.localeCompare(b.position_class, "en", { numeric: true, sensitivity: "base" }));
}

// ---- Plain tabs with an overflow (prototype, Derryn 14 Nov 2026) -------------------------------
//
// The panel's tabs as one flat row, ordered by use, the ones that don't fit folded into a last
// "⋯ N" tab (the shared Tabs with `overflow`):
//   Summary · Operations · Maintenance · Monitoring · RCM · FME(C)A · Models · History
// Maintenance has Tasks (its tasks, packages and forecasts in one tree-table, with no views inside
// it since 22 Nov 2026) · Strategy (the asset's packages and how their visits meet; operators only,
// 12 Dec 2026); Monitoring has Readings (Measurements) · Life left (Condition
// monitoring: the chance of failing soon and the life left); Models is one view, its missions rows
// under their models (it had Life models · Missions until 22 Nov 2026). History is the Failure reports; on a product's design it's "Field reports" (the
// reports on the items built from the product).
//
// It's a layer over the tabs above, not a new set of them: every view is one of TABS (plus the
// ?mview= the Maintenance and LSA bodies read), so the address still names the tab and every old
// address (?tab=lsa, ?tab=condition, …) opens its tab and inner view (panelView). A view a row
// hasn't (tabsFor) is left out, and a tab with no views for the row isn't shown (never greyed); the
// order never changes. A tab no panel tab names (Parts and stock, Classes, Signals, when switched
// on) stays a tab of its own at the end of the row. Off, the panel shows the flat TABS row.
export const EXPLORER_PANEL_TABS = true;

export const PANEL_TABS = [
  { id: "summary", label: "Summary", views: [{ id: "summary", tab: "summary" }] },
  { id: "operations", label: "Operations", views: [{ id: "operations", tab: "operations" }] },
  {
    id: "maintenance", label: "Maintenance", title: "The maintenance tasks here and below, the packages they're done in, and their forecasts",
    designTitle: "The maintenance programme here: its tasks and what each needs",
    // The tree-table of tasks, packages and forecasts (Derryn, 22 Nov 2026: no sub-tabs inside it),
    // and beside it (Derryn, 12 Dec 2026) the packages' strategy: operators only (`operators`).
    views: [{ id: "tasks", label: "Tasks", tab: "maintenance" }, { id: "strategy", label: "Strategy", tab: "strategy", operators: true }],
  },
  {
    id: "monitoring", label: "Monitoring", title: "Readings at every measuring point, and the life left",
    views: [
      { id: "readings", label: "Readings", tab: "measurements" },
      { id: "risk", label: "Life left", tab: "condition" },
    ],
  },
  { id: "rcm", label: "RCM", views: [{ id: "rcm", tab: "rcm" }] },
  { id: "fmea", label: "FME(C)A", views: [{ id: "fmea", tab: "fmea" }] },
  // One view (22 Nov 2026): the models, each with the missions flown on it as rows under it.
  { id: "models", label: "Models", views: [{ id: "models", tab: "models" }] },
  { id: "missions", label: "Missions", views: [{ id: "missions", tab: "missions" }] },
  { id: "history", label: "History", designLabel: "Field reports", views: [{ id: "reports", label: "Failure reports", tab: "reports" }] },
];

// The tabs a row has: [{id, label, title, views: [{id, label, tab, mview, title}]}], each with
// only the views the row has, and no tab without one. `preview`: MENU_PREVIEW is on (a view marked
// `preview` shows only then; none is today). A view's `kinds` limits it to those kinds of row.
// `operators`: the person is one of Reliafy Maintenance's operators (useRoles().has.maintenance);
// a view marked `operators` (Maintenance › Strategy) is offered only then, and never comes back as
// a tab of its own without it.
export function panelTabsFor(row, { preview = false, operators = false } = {}) {
  const tabs = tabsFor(row);
  const has = new Map(tabs.map((t) => [t.id, t]));
  const design = isDesignRow(row);
  const used = new Set(operators ? [] : TABS.filter((t) => t.operators).map((t) => t.id));
  const out = [];
  for (const p of PANEL_TABS) {
    const views = p.views.filter((v) => has.has(v.tab) && !(v.preview && !preview) && !(v.operators && !operators) && !(v.asset && design)
      && !(v.kinds && !v.kinds.includes(row.type)))
      .map((v) => ({ ...v, label: v.label || p.label, title: v.title || has.get(v.tab).title }));
    if (!views.length) continue;
    views.forEach((v) => used.add(v.tab));
    // A tab with one view says what that view is on hover (a design's Field reports: the reports
    // on the items built from the product; a class's Monitoring: its positions' risk).
    const title = views.length === 1 ? views[0].title : (design && p.designTitle) || p.title;
    out.push({ id: p.id, label: (design && p.designLabel) || p.label, title, views });
  }
  // A tab no panel tab names (switched back on): a tab of its own.
  for (const t of tabs) {
    if (!used.has(t.id)) out.push({ id: t.id, label: t.label, title: t.title, views: [{ id: t.id, label: t.label, tab: t.id, title: t.title }] });
  }
  return out;
}

// Where the row's panel is: {tab, view} (panel tab and inner view ids) for the tab shown (shownTab)
// and the ?mview= in the address. A view that names an mview is picked only with that mview; else
// the view for the tab with none. Null for a row with no tabs.
export function panelView(tab, row, { mview = null, preview = false, operators = false } = {}) {
  const shown = shownTab(tab, row);
  // A view not offered to this person (Strategy, not an operator): the row's Summary.
  if (!operators && BY_ID.get(shown)?.operators) return panelView(DEFAULT_TAB, row, { mview, preview });
  let plain = null;
  for (const p of panelTabsFor(row, { preview, operators })) {
    for (const v of p.views) {
      if (v.tab !== shown) continue;
      if (v.mview && v.mview === mview) return { tab: p.id, view: v.id };
      if (!v.mview && !plain) plain = { tab: p.id, view: v.id };
    }
  }
  return plain;
}

// The address tab and ?mview= that open a panel tab's view: {tab, mview} (mview null: none).
// `view` left out: the tab's first view. Null: the row hasn't that tab.
export function viewTarget(row, tabId, viewId = null, { preview = false, operators = false } = {}) {
  const p = panelTabsFor(row, { preview, operators }).find((x) => x.id === tabId);
  if (!p) return null;
  const v = (viewId && p.views.find((x) => x.id === viewId)) || p.views[0];
  return { tab: v.tab, mview: v.mview || null };
}

// The tree-table tabs: each one's rows hang under positions, so on it the tree is arranged by
// positions and the Positions / Locations / Classes switch is locked, saying why. One list for
// both (the arrangement the tree takes and the switch's lock), so a tab can never force the
// positions tree while the switch still looks live: clicking Locations then changed nothing (the
// Maintenance tab did, until 23 Nov 2026).
const POSITIONS_TREE_TABS = {
  operations: () => `A duty is set on a position, so ${tabPlace("operations")} shows the positions tree`,
  maintenance: () => `Tasks hang under their positions, so ${tabPlace("maintenance")} shows the positions tree`,
  measurements: () => `Measurements hang under their positions, so ${tabPlace("measurements")} shows the positions tree`,
  models: () => `Models and their missions hang under their positions, so ${tabPlace("models")} shows the positions tree`,
  missions: () => `Missions belong to positions, so ${tabPlace("missions")} shows the positions tree`,
  rcm: () => "RCM is by position, so the RCM tab shows the positions tree",
  fmea: () => "FME(C)A is by position, so the FME(C)A tab shows the positions tree",
};
export const TREE_TABLE_TABS = new Set(Object.keys(POSITIONS_TREE_TABS));

// Why the tree is by positions on `tab` (the switch's lock, its tooltip), or null: any arrangement.
export function positionsTreeLock(tab) {
  return POSITIONS_TREE_TABS[tab]?.() ?? null;
}

// The words that name where an address tab is, for text that sends you there ("Models › Life
// models"; with the panel tabs off, the old tab's name: "Modelling").
export function tabPlace(tab) {
  const old = TABS.find((t) => t.id === tab)?.label || tab;
  // A tab folded into another (the LSA into Maintenance): the one it opens.
  if (EXPLORER_PANEL_TABS && TAB_ALIASES[tab] && TAB_ALIASES[tab] !== tab) return tabPlace(TAB_ALIASES[tab]);
  if (!EXPLORER_PANEL_TABS) return old;
  for (const p of PANEL_TABS) {
    const v = p.views.find((x) => x.tab === tab && !x.mview);
    // A view everyone has is named by its tab alone when it's the only one everyone sees (Tasks:
    // Strategy is the operators' only), so the words are right for anyone reading them.
    const all = p.views.filter((x) => !x.operators);
    if (v) return all.length > 1 || v.operators ? `${p.label} › ${v.label}` : p.label;
  }
  return old;
}
