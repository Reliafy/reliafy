import test from "node:test";
import assert from "node:assert/strict";
import {
  DEFAULT_TAB, EXPLORER_LSA_TAB, EXPLORER_PARTS_CLASSES_TABS, EXPLORER_SIGNALS_TAB, TABS, forecastRedirect, maintenanceRedirect, sparesForecastLink, branchOf, classesInBranch, isDesignRow, isProductRow, partsInBranch, rowKind, shownTab, tabParam, tabsFor, pickAssetText,
  addressTab, hasTabBar, tabCarried, tabForArrangement, TREE_TABLE_TABS, positionsTreeLock,
} from "./explorerTabs.js";
import { arrangementFor } from "./assetTree.js";

const pos = { type: "pos" };
const item = { type: "item" };
const loc = { type: "loc" };

// Parts and stock, Classes and Signals are switched off for now (EXPLORER_PARTS_CLASSES_TABS,
// EXPLORER_SIGNALS_TAB): `shown(ids)` is the tab list a row has with the switches as they are.
const shown = (ids) => ids.filter((id) => (EXPLORER_PARTS_CLASSES_TABS || (id !== "parts" && id !== "classes"))
  && (EXPLORER_SIGNALS_TAB || id !== "signals") && (EXPLORER_LSA_TAB || id !== "lsa"));

test("Signals is hidden for now, on every kind of row, behind one switch", () => {
  assert.equal(EXPLORER_SIGNALS_TAB, false);
  const asset = { type: "pos", ref: { name: "Pump" } };
  const product = { type: "pos", ref: { design: { rev: "A" } } };
  const fitted = { type: "item", ref: { fitted_to: { id: "p" } } };
  for (const r of [pos, item, loc, asset, product, fitted, { type: "pos", ref: { in_design: true } }, { type: "group" }]) {
    assert.ok(!tabsFor(r).some((t) => t.id === "signals"));
    assert.equal(shownTab("signals", r), "summary");
  }
  // An address that names it shows Summary.
  assert.equal(tabParam("signals"), "summary");
  // Its entry stays, for when it comes back.
  assert.equal(TABS.find((t) => t.id === "signals").label, "Signals");
  assert.deepEqual(tabsFor(item).map((t) => t.id), ["summary", "operations", "reports", "measurements"]);
});

test("Parts and stock and Classes are hidden for now, on assets and designs alike, behind one switch", () => {
  assert.equal(EXPLORER_PARTS_CLASSES_TABS, false);
  const asset = { type: "pos", ref: { name: "Pump" } };
  const product = { type: "pos", ref: { design: { rev: "A" } } };
  const designLoc = { type: "loc", ref: { design_of: "d", in_design: true } };
  for (const r of [pos, loc, asset, product, designLoc, { type: "pos", ref: { in_design: true } }]) {
    assert.ok(!tabsFor(r).some((t) => t.id === "parts" || t.id === "classes"));
    assert.equal(shownTab("parts", r), "summary");
    assert.equal(shownTab("classes", r), "summary");
  }
  // An address that names one shows Summary.
  assert.equal(tabParam("parts"), "summary");
  assert.equal(tabParam("classes"), "summary");
  // Their entries stay, for when they come back.
  assert.equal(TABS.find((t) => t.id === "parts").label, "Parts and stock");
  assert.equal(TABS.find((t) => t.id === "classes").label, "Classes");
  assert.deepEqual(tabsFor(pos).map((t) => t.id), shown(["summary", "rcm", "fmea", "maintenance", "strategy", "operations", "reports", "models", "missions", "condition", "measurements", "lsa", "signals"]));
  assert.deepEqual(tabsFor(product).map((t) => t.id), shown(["summary", "rcm", "fmea", "maintenance", "reports", "models", "missions", "lsa"]));
});

test("a position has Summary, RCM, FME(C)A, Failure reports, Parts and stock, Classes and Signals; an item Summary, Failure reports and Signals; a location all but Signals; headings only Summary", () => {
  assert.deepEqual(tabsFor(pos).map((t) => t.id), shown(["summary", "rcm", "fmea", "maintenance", "strategy", "operations", "reports", "parts", "classes", "models", "missions", "condition", "measurements", "lsa", "signals"]));
  assert.equal(TABS.find((t) => t.id === "fmea").label, "FME(C)A");
  assert.equal(shownTab("fmea", pos), "fmea");
  assert.equal(shownTab("fmea", item), "summary");
  assert.equal(tabParam("fmea"), "fmea");
  // The Packages tab became the LSA tab (9 Nov 2026), and the LSA went into the Maintenance tab's
  // one table (22 Nov 2026): an old ?tab=lsa or ?tab=packages address opens Maintenance.
  assert.equal(EXPLORER_LSA_TAB, false);
  assert.equal(tabParam("lsa"), "maintenance");
  assert.equal(tabParam("packages"), "maintenance");
  assert.equal(TABS.find((t) => t.id === "lsa").label, "LSA");
  assert.match(TABS.find((t) => t.id === "lsa").title, /^Logistic support analysis: what each task needs/);
  assert.deepEqual(tabsFor(item).map((t) => t.id), shown(["summary", "operations", "reports", "measurements", "signals"]));
  // A place opens its positions' RCM (the Assets page opens the Explorer on the place).
  assert.deepEqual(tabsFor(loc).map((t) => t.id), shown(["summary", "rcm", "fmea", "maintenance", "strategy", "reports", "parts", "classes", "condition", "measurements", "lsa"]));
  assert.equal(TABS.find((t) => t.id === "parts").label, "Parts and stock");
  assert.equal(TABS.find((t) => t.id === "classes").label, "Classes");
  assert.deepEqual(tabsFor({ type: "group" }).map((t) => t.id), ["summary"]);
  assert.deepEqual(tabsFor(null), []);
  assert.equal(DEFAULT_TAB, "summary");
  assert.ok(TABS.every((t) => t.label && t.title));
  // Order: Summary, RCM, Failure reports, then Signals.
  assert.equal(TABS.at(-1).id, "signals");
  assert.equal(TABS.at(-1).label, "Signals");
  assert.equal(TABS.find((t) => t.id === "reports").label, "Failure reports");
});

test("Measurements: positions, locations and items (before Signals), never a design's rows or a heading", () => {
  const m = TABS.find((t) => t.id === "measurements");
  assert.equal(m.label, "Measurements");
  assert.deepEqual(m.kinds, ["pos", "loc", "item"]);
  // Then LSA (Packages, Derryn, 8 Nov 2026; renamed 9 Nov), then Signals.
  assert.equal(TABS.findIndex((t) => t.id === "measurements") + 1, TABS.findIndex((t) => t.id === "lsa"));
  assert.equal(TABS.findIndex((t) => t.id === "lsa") + 1, TABS.findIndex((t) => t.id === "signals"));
  assert.equal(tabParam("measurements"), "measurements");
  assert.equal(shownTab("measurements", loc), "measurements");
  assert.equal(shownTab("measurements", { type: "group" }), "summary");
  for (const r of [{ type: "pos", ref: { design: { rev: "A" } } }, { type: "pos", ref: { in_design: true } },
    { type: "loc", ref: { design_of: "p1" } }]) {
    assert.ok(!tabsFor(r).some((t) => t.id === "measurements"));
    assert.equal(shownTab("measurements", r), "summary");
  }
});

test("the tab picked stays while walking the tree, Summary where a row hasn't it", () => {
  assert.equal(shownTab("rcm", pos), "rcm");
  assert.equal(shownTab("rcm", item), "summary");
  assert.equal(shownTab("signals", item), EXPLORER_SIGNALS_TAB ? "signals" : "summary");
  assert.equal(shownTab("signals", loc), "summary");
  assert.equal(shownTab("rcm", loc), "rcm");
  assert.equal(shownTab("reports", loc), "reports");
  assert.equal(shownTab("reports", { type: "group" }), "summary");
  assert.equal(shownTab("nope", pos), "summary");
});

test("the address names the tab", () => {
  assert.equal(tabParam("rcm"), "rcm");
  assert.equal(tabParam("reports"), "reports");
  assert.equal(tabParam("signals"), EXPLORER_SIGNALS_TAB ? "signals" : "summary");
  assert.equal(tabParam("work"), "summary");
  assert.equal(tabParam(null), "summary");
});

test("a product's design has no maintenance: no Measurements, Signals or stock; it keeps RCM, FME(C)A, Parts (the parts list), Classes and the LSA (its programme's logistics), and its built items' Failure reports", () => {
  const top = { type: "pos", ref: { design: { rev: "C" } } };
  const inside = { type: "pos", ref: { in_design: true } };
  const asset = { type: "pos", ref: { name: "Pump" } };
  for (const r of [top, inside]) {
    assert.ok(isDesignRow(r));
    assert.deepEqual(tabsFor(r).map((t) => t.id), shown(["summary", "rcm", "fmea", "maintenance", "reports", "parts", "classes", "models", "missions", "lsa"]));
    if (EXPLORER_PARTS_CLASSES_TABS) assert.equal(tabsFor(r).find((t) => t.id === "parts").label, "Parts");
    // The LSA is folded into Maintenance (a task's What it needs opens from the task).
    assert.equal(shownTab("lsa", r), "summary");
    assert.equal(shownTab("measurements", r), "summary");
    // Failure reports: the reports raised on the items built from the product, here and below.
    const reports = tabsFor(r).find((t) => t.id === "reports");
    assert.equal(reports.label, "Failure reports");
    assert.match(reports.title, /items built from this product/);
    assert.equal(shownTab("reports", r), "reports");
    assert.equal(shownTab("signals", r), "summary");
    assert.equal(shownTab("parts", r), EXPLORER_PARTS_CLASSES_TABS ? "parts" : "summary");
  }
  assert.ok(isProductRow(top));
  assert.ok(!isProductRow(inside));
  // The product's row is headed "Product"; its design's positions stay "Position".
  assert.equal(rowKind(top), "Product");
  assert.equal(rowKind(inside), "Position");
  assert.equal(rowKind(asset), "Position");
  assert.equal(rowKind({ type: "item", ref: {} }), "Item");
  assert.equal(rowKind({ type: "cls", ref: {} }), "Item class"); // the Explorer by Classes
  assert.equal(rowKind({ type: "group", ref: {} }), "");
  // An asset (an item's tree built from a design is an asset too) keeps everything.
  assert.ok(!isDesignRow(asset));
  assert.ok(!isDesignRow({ type: "pos", ref: { design_position_id: "d1" } }));
  assert.deepEqual(tabsFor(asset).map((t) => t.id), shown(["summary", "rcm", "fmea", "maintenance", "strategy", "operations", "reports", "parts", "classes", "models", "missions", "condition", "measurements", "lsa", "signals"]));
  if (EXPLORER_PARTS_CLASSES_TABS) assert.equal(tabsFor(asset).find((t) => t.id === "parts").label, "Parts and stock");
  assert.equal(tabsFor(asset).find((t) => t.id === "reports").title, "What has failed here and below, and what was done about it");
  // The tab list itself is unchanged by a design row.
  assert.equal(TABS.find((t) => t.id === "parts").label, "Parts and stock");
});

test("a branch's parts and classes: what's kept or used there and inside it", () => {
  const rows = new Map([
    ["site", { key: "site", type: "loc", ref: {}, kids: ["store", "p1"] }],
    ["store", { key: "store", type: "loc", ref: {}, kids: [] }],
    ["p1", { key: "p1", type: "pos", ref: { position_class: "Pump" }, kids: ["p2"] }],
    ["p2", { key: "p2", type: "pos", ref: { position_class: "Motor" }, kids: [] }],
    ["other", { key: "other", type: "pos", ref: { position_class: "Fan" }, kids: [] }],
  ]);
  const display = { rows };
  const site = branchOf(display, "site");
  assert.deepEqual([...site.loc].sort(), ["site", "store"]);
  assert.deepEqual([...site.pos].sort(), ["p1", "p2"]);
  assert.deepEqual([...branchOf(display, "nope").pos], []);
  const parts = [
    { id: "a", stock: [{ location: { id: "store" } }], used_at: [] },
    { id: "b", stock: [], used_at: [{ position: { id: "p2" } }] },
    { id: "c", stock: [{ location: { id: "elsewhere" } }], used_at: [{ position: { id: "other" } }] },
  ];
  assert.deepEqual(partsInBranch(parts, site).map((p) => p.id), ["a", "b"]);
  assert.deepEqual(partsInBranch(parts, branchOf(display, "p1")).map((p) => p.id), ["b"]);
  // A design's parts list: by parts lists only, never by stock.
  assert.deepEqual(partsInBranch(parts, site, { design: true }).map((p) => p.id), ["b"]);
  assert.deepEqual(classesInBranch(display, site), [{ position_class: "Motor", class_key: "Motor", here: 1 },
    { position_class: "Pump", class_key: "Pump", here: 1 }]);
});

test("a product's design locations have the design's tabs: no Failure reports, Signals, or Parts and stock", () => {
  const designLoc = { type: "loc", ref: { name: "Forward left arm", design_of: "d", in_design: true } };
  assert.ok(isDesignRow(designLoc));
  assert.deepEqual(tabsFor(designLoc).map((t) => t.id), shown(["summary", "rcm", "fmea", "maintenance", "classes", "lsa"]));
  assert.equal(rowKind(designLoc), "Design location");
  assert.equal(shownTab("reports", designLoc), "summary");
  assert.equal(shownTab("parts", designLoc), "summary");
  // A location a built item carries is a real place on a real thing: the usual location tabs.
  const carried = { type: "loc", ref: { name: "Forward left arm", carried_by: "b" } };
  assert.ok(!isDesignRow(carried));
  assert.deepEqual(tabsFor(carried).map((t) => t.id), shown(["summary", "rcm", "fmea", "maintenance", "strategy", "reports", "parts", "classes", "condition", "measurements", "lsa"]));
  assert.equal(rowKind(carried), "Location");
  // A design's positions keep their Parts (the parts list), and have their built items' Failure reports.
  const designPos = { type: "pos", ref: { name: "Motor 1", in_design: true } };
  assert.deepEqual(tabsFor(designPos).map((t) => t.id), shown(["summary", "rcm", "fmea", "maintenance", "reports", "parts", "classes", "models", "missions", "lsa"]));
});

test("an item class has Condition monitoring, Forecast and Spares, and opens on Condition monitoring", () => {
  const cls = { type: "cls", ref: { id: "c1", name: "Pumps" } };
  const tabs = tabsFor(cls);
  assert.deepEqual(tabs.map((t) => t.id), ["condition", "forecast", "spares"]);
  assert.deepEqual(tabs.slice(1).map((t) => t.label), ["Forecast", "Spares"]);
  // Only a class has them: never a position, item, place or a design's row.
  for (const r of [pos, item, loc, { type: "group" }, { type: "pos", ref: { in_design: true } }]) {
    assert.ok(!tabsFor(r).some((t) => t.id === "forecast" || t.id === "spares"));
  }
  assert.equal(shownTab("forecast", cls), "forecast");
  assert.equal(shownTab("spares", pos), "summary");
  assert.equal(addressTab("spares", { arrange: "classes", sel: "cls:pump" }), "spares");
  assert.equal(tabs[0].label, "Condition monitoring");
  assert.equal(tabs[0].title, "Each position of this class with its risk now, highest first");
  // The address names it (?tab=condition).
  assert.equal(tabParam("condition"), "condition");
  // A class has no Summary: with no tab picked, or one a class doesn't have, it shows its own.
  assert.equal(shownTab(DEFAULT_TAB, cls), "condition");
  assert.equal(shownTab("condition", cls), "condition");
  for (const other of ["rcm", "reports", "lsa", "models", "nope"]) assert.equal(shownTab(other, cls), "condition");
  // Walking from a class to another row keeps the usual rule: the tab picked if the row has it
  // (a position on an asset does), else Summary.
  assert.equal(shownTab("condition", pos), "condition");
  // A place has it too (its positions' risk); an item, a heading and a design's position don't.
  assert.equal(shownTab("condition", loc), "condition");
  for (const r of [item, { type: "group" }, { type: "pos", ref: { in_design: true } }]) {
    assert.ok(!tabsFor(r).some((t) => t.id === "condition"));
    assert.equal(shownTab("condition", r), "summary");
  }
  assert.equal(shownTab("rcm", pos), "rcm");
  assert.equal(shownTab("condition", null), "summary");
});

test("a position on an asset has Condition monitoring too: the same tab as a class's, with its own hover text", () => {
  const asset = { type: "pos", ref: { id: "p1", name: "Feed pump 1" } };
  const mine = tabsFor(asset).find((t) => t.id === "condition");
  const classes = tabsFor({ type: "cls", ref: { id: "c1" } }).find((t) => t.id === "condition");
  // One id and one label, so the tab stays picked from a class to a position and between positions.
  assert.equal(mine.label, "Condition monitoring");
  assert.equal(mine.label, classes.label);
  assert.match(mine.title, /^Risk now here and below/);
  assert.notEqual(mine.title, classes.title);
  assert.equal(shownTab("condition", asset), "condition");
  assert.equal(shownTab("condition", { type: "pos", ref: { id: "p2" } }), "condition");
  // A position keeps its Summary: with no tab picked it opens on Summary, not on this one.
  assert.equal(shownTab(DEFAULT_TAB, asset), "summary");
  // Assets only: not a product's own row, a position of its design, or a design location.
  const product = { type: "pos", ref: { design: { rev: "A" } } };
  const inDesign = { type: "pos", ref: { in_design: true } };
  const designLoc = { type: "loc", ref: { design_of: "d", in_design: true } };
  for (const r of [product, inDesign, designLoc]) {
    assert.ok(!tabsFor(r).some((t) => t.id === "condition"));
    assert.equal(shownTab("condition", r), "summary");
  }
  // A place has it (its positions' risk, Derryn 22 Nov 2026), with its own hover text.
  assert.match(tabsFor(loc).find((t) => t.id === "condition").title, /^Risk now at this place/);
  // Not an item (its risk is its position's) or a heading.
  for (const r of [item, { type: "item", ref: { fitted_to: { id: "p" } } }, { type: "group" }]) {
    assert.ok(!tabsFor(r).some((t) => t.id === "condition"));
    assert.equal(shownTab("condition", r), "summary");
  }
  // The entry itself: assets only, a class and a position.
  const entry = TABS.find((t) => t.id === "condition");
  assert.deepEqual(entry.kinds, ["cls", "pos", "loc"]);
  assert.equal(entry.asset, true);
});

test("the tab bar: two tabs or more, or one that isn't Summary", () => {
  assert.ok(hasTabBar({ type: "cls", ref: {} })); // Condition monitoring, Forecast, Spares
  assert.ok(hasTabBar(pos));
  assert.ok(hasTabBar(item));
  assert.ok(!hasTabBar({ type: "group" })); // Summary alone
  assert.ok(!hasTabBar(null));
});

test("Condition monitoring comes along when the tree's arrangement changes: positions have it everywhere", () => {
  for (const m of ["positions", "locations", "classes"]) {
    assert.equal(tabForArrangement("condition", m), "condition");
    assert.equal(tabForArrangement("reports", m), "reports");
    assert.equal(tabForArrangement("summary", m), "summary");
  }
  // A class's own tabs (Forecast, Spares) are left behind off Classes: no other row has them.
  for (const m of ["positions", "locations"]) {
    assert.equal(tabForArrangement("forecast", m), "summary");
    assert.equal(tabForArrangement("spares", m), "summary");
  }
  assert.equal(tabForArrangement("forecast", "classes"), "forecast");
});

test("walking on from a class keeps its Condition monitoring on a position, when the address names no tab", () => {
  const cls = { type: "cls", ref: { id: "pump" } };
  const asset = { type: "pos", ref: { name: "Pump A" } };
  assert.equal(tabCarried(cls, asset), "condition");
  // The address names a tab: that one is the tab picked, so nothing is added.
  assert.equal(tabCarried(cls, asset, { named: true }), null);
  // Rows that haven't the tab (a design's position, an item, a place, a group), and another class.
  for (const to of [{ type: "pos", ref: { in_design: true } }, item, { type: "group" }, cls, null]) {
    assert.equal(tabCarried(cls, to), null);
  }
  // A place has it too.
  assert.equal(tabCarried(cls, loc), "condition");
  // Only a class shows a tab nobody picked: from any other row there's nothing to carry.
  for (const from of [asset, item, loc, { type: "group" }, null]) assert.equal(tabCarried(from, asset), null);
});

test("an address with a class picked by Classes opens on the class's tab, whatever tab it names", () => {
  const cls = { arrange: "classes", sel: "cls:pump" };
  assert.equal(addressTab("rcm", cls), "condition");
  assert.equal(addressTab("reports", cls), "condition");
  assert.equal(addressTab(null, cls), "condition");
  // A position picked, or another arrangement: the tab asked for, as ever.
  assert.equal(addressTab("rcm", { arrange: "classes", sel: "p1" }), "rcm");
  assert.equal(addressTab("rcm", { arrange: "positions", sel: "cls:pump" }), "rcm");
  assert.equal(addressTab("packages", {}), "maintenance");
  assert.equal(addressTab("nonsense"), "summary");
});

// ---- Plain tabs with an overflow (prototype) --------------------------------------------------
import {
  EXPLORER_PANEL_TABS, PANEL_TABS, panelTabsFor, panelView, tabPlace, viewTarget,
} from "./explorerTabs.js";

const shape = (tabs) => tabs.map((t) => [t.id, t.views.map((v) => v.id)]);
const labels = (tabs) => tabs.map((t) => t.label);
const asset = { type: "pos", ref: { name: "Pump" } };
const product = { type: "pos", ref: { design: { rev: "A" } } };

test("the panel tabs are on in this branch and every view is a tab that exists", () => {
  assert.equal(EXPLORER_PANEL_TABS, true);
  const ids = new Set(TABS.map((t) => t.id));
  for (const p of PANEL_TABS) for (const v of p.views) assert.ok(ids.has(v.tab), v.tab);
  // Ordered by use; the order never changes.
  assert.deepEqual(PANEL_TABS.map((p) => p.id), ["summary", "operations", "maintenance", "monitoring", "rcm", "fmea", "models", "missions", "history"]);
});

test("an asset's position: nine tabs by use, Maintenance one table with no inner views, Monitoring and Models with theirs", () => {
  assert.deepEqual(labels(panelTabsFor(asset)), ["Summary", "Operations", "Maintenance", "Monitoring", "RCM", "FME(C)A", "Models", "Missions", "History"]);
  const s = Object.fromEntries(shape(panelTabsFor(asset)));
  // Derryn, 22 Nov 2026: no sub-tabs on Maintenance (packages and forecasts are rows of its table).
  assert.deepEqual(s.maintenance, ["tasks"]);
  assert.deepEqual(s.monitoring, ["readings", "risk"]);
  assert.deepEqual(s.models, ["models"]);
  assert.match(panelTabsFor(asset).find((t) => t.id === "maintenance").title, /packages/);
  const mon = panelTabsFor(asset).find((t) => t.id === "monitoring");
  assert.deepEqual(mon.views.map((v) => v.label), ["Readings", "Life left"]);
  for (const t of panelTabsFor(asset).filter((x) => x.views.length > 1)) for (const v of t.views) assert.ok(v.label.length <= 13, v.label);
});

test("a product's design position: seven tabs, no Monitoring; its History is Field reports", () => {
  const tabs = panelTabsFor(product);
  assert.deepEqual(labels(tabs), ["Summary", "Maintenance", "RCM", "FME(C)A", "Models", "Missions", "Field reports"]);
  assert.deepEqual(tabs.find((t) => t.id === "maintenance").views.map((v) => v.id), ["tasks"]);
  assert.match(tabs.find((t) => t.id === "history").title, /items built from this product/);
  assert.deepEqual(labels(panelTabsFor({ type: "pos", ref: { in_design: true } })), labels(tabs));
  // A design location has no History at all, and no LSA tab of its own.
  assert.deepEqual(labels(panelTabsFor({ type: "loc", ref: { design_of: "d", in_design: true } })), ["Summary", "Maintenance", "RCM", "FME(C)A"]);
});

test("locations, items, classes and headings have only the tabs their kind has, in the same order", () => {
  assert.deepEqual(labels(panelTabsFor(loc)), ["Summary", "Maintenance", "Monitoring", "RCM", "FME(C)A", "History"]);
  assert.deepEqual(panelTabsFor(loc).find((t) => t.id === "monitoring").views.map((v) => v.id), ["readings", "risk"]);
  assert.deepEqual(labels(panelTabsFor(item)), ["Summary", "Operations", "Monitoring", "History"]);
  // A class: Monitoring on the risk view, then its Forecast and Spares, each a tab of its own.
  const cls = { type: "cls" };
  assert.deepEqual(shape(panelTabsFor(cls)), [["monitoring", ["risk"]], ["forecast", ["forecast"]], ["spares", ["spares"]]]);
  assert.deepEqual(panelView("summary", cls), { tab: "monitoring", view: "risk" });
  assert.deepEqual(panelTabsFor({ type: "group" }).map((t) => t.id), ["summary"]);
});

test("old addresses open their tab and inner view", () => {
  const at = (value, mview = null, opts = {}) => panelView(tabParam(value), asset, { mview, ...opts });
  assert.deepEqual(at("rcm"), { tab: "rcm", view: "rcm" });
  assert.deepEqual(at("fmea"), { tab: "fmea", view: "fmea" });
  assert.deepEqual(at("models"), { tab: "models", view: "models" });
  assert.deepEqual(at("missions"), { tab: "missions", view: "missions" });
  assert.deepEqual(at("maintenance"), { tab: "maintenance", view: "tasks" });
  // The old Maintenance views all open the one table.
  assert.deepEqual(at("lsa"), { tab: "maintenance", view: "tasks" });
  assert.deepEqual(at("packages"), { tab: "maintenance", view: "tasks" });
  assert.deepEqual(at("lsa", "packages"), { tab: "maintenance", view: "tasks" });
  assert.deepEqual(at("maintenance", "forecast"), { tab: "maintenance", view: "tasks" });
  assert.deepEqual(at("measurements"), { tab: "monitoring", view: "readings" });
  assert.deepEqual(at("condition"), { tab: "monitoring", view: "risk" });
  assert.deepEqual(at("reports"), { tab: "history", view: "reports" });
  assert.deepEqual(at(null), { tab: "summary", view: "summary" });
  assert.deepEqual(panelView("reports", product), { tab: "history", view: "reports" });
  assert.deepEqual(panelView("condition", product), { tab: "summary", view: "summary" });
});

test("an old Maintenance sub-tab address becomes the one table's own", () => {
  const go = (q, opts) => maintenanceRedirect(new URLSearchParams(q), opts)?.toString() ?? null;
  // A package open in Packages: its row's details.
  assert.equal(go("tab=lsa&mview=packages&package=k1&sel=mw"), "tab=maintenance&sel=mw&mpkg=k1");
  // A task's LSA in What it needs: the task, with What it needs.
  assert.equal(go("tab=lsa&task=t1&sel=en"), "tab=maintenance&sel=en&mtask=t1&needs=1");
  // The Forecast and the Spares views: the one table (forecastRedirect sends them to the spares forecast).
  assert.equal(go("tab=maintenance&mview=forecast&sel=mw"), "tab=maintenance&sel=mw");
  assert.equal(go("tab=lsa&mview=spares&sel=en&packaging=en"), "tab=maintenance&sel=en");
  assert.equal(go("tab=packages&sel=mw"), "tab=maintenance&sel=mw");
  // A product's page names the tab ?view=.
  assert.equal(go("view=lsa&sel=d", { tabKey: "view" }), "view=maintenance&sel=d");
  // Not an old address: nothing to do.
  assert.equal(go("tab=maintenance&sel=mw"), null);
  assert.equal(go("tab=models&mview=x"), null);
});

test("an old Explorer forecast address opens the spares forecast, filled in from where it was", () => {
  const go = (q) => forecastRedirect(new URLSearchParams(q));
  assert.equal(go("tab=maintenance&forecast=p1&root=a1"), "/forecasts/spares?from=position%3Ap1&root=a1");
  assert.equal(go("tab=maintenance&mview=spares&sel=p2"), "/forecasts/spares?from=position%3Ap2");
  assert.equal(go("tab=maintenance&sel=MF:MT:t9&root=a1"), "/forecasts/spares?from=task%3At9&root=a1");
  assert.equal(go("tab=maintenance&sel=MF:MP:k1"), "/forecasts/spares");
  assert.equal(go("tab=maintenance&sel=p2"), null);
  assert.equal(sparesForecastLink({ position: "p", task: "t" }), "/forecasts/spares?from=task%3At");
});

test("a tab or view picked names the address tab and mview to open", () => {
  assert.deepEqual(viewTarget(asset, "maintenance"), { tab: "maintenance", mview: null });
  assert.deepEqual(viewTarget(asset, "monitoring"), { tab: "measurements", mview: null });
  assert.deepEqual(viewTarget(asset, "monitoring", "risk"), { tab: "condition", mview: null });
  assert.deepEqual(viewTarget(asset, "models"), { tab: "models", mview: null });
  assert.deepEqual(viewTarget(asset, "models", "missions"), { tab: "models", mview: null });
  assert.deepEqual(viewTarget(asset, "history"), { tab: "reports", mview: null });
  assert.deepEqual(viewTarget({ type: "cls" }, "monitoring"), { tab: "condition", mview: null });
  assert.equal(viewTarget(item, "rcm"), null);
});

test("text that sends you to a tab names it as the row shows it", () => {
  assert.equal(tabPlace("models"), "Models");
  assert.equal(tabPlace("lsa"), "Maintenance");
  assert.equal(tabPlace("maintenance"), "Maintenance");
  assert.equal(tabPlace("measurements"), "Monitoring › Readings");
  assert.equal(tabPlace("condition"), "Monitoring › Life left");
  assert.equal(tabPlace("rcm"), "RCM");
  assert.equal(tabPlace("reports"), "History");
});

test("positions built from a product's design count under their design position, whatever their text", () => {
  const rows = new Map([
    ["a", { key: "a", type: "pos", ref: { position_class: "Motor", class_key: "design:m1", class_label: "UAV › Motor 1" }, kids: [] }],
    ["b", { key: "b", type: "pos", ref: { position_class: "Brushless", class_key: "design:m1", class_label: "UAV › Motor 1" }, kids: [] }],
    ["c", { key: "c", type: "pos", ref: { position_class: "Motor" }, kids: [] }],
  ]);
  const branch = { pos: new Set(["a", "b", "c"]), loc: new Set() };
  assert.deepEqual(classesInBranch({ rows }, branch), [
    { position_class: "Motor", class_key: "Motor", here: 1 },
    { position_class: "UAV › Motor 1", class_key: "design:m1", here: 2 },
  ]);
});

// ---- Tabs at every level of the tree (Derryn, 21 Nov 2026) ------------------------------------
// A place opened by Positions shows the positions above its own (House > Outdoor & grounds) as
// via rows. Picking one took the tab bar away (a group: Summary alone). It's a position: the
// panel shows it with every tab a position has, each reading what's there and below it.
import { buildDisplay, panelRow, isViaRow } from "./assetTree.js";

const PLACE_TREE = {
  positions: [
    { id: "pool", name: "Swimming Pool", parent_id: null, via: "outdoor", location_id: "yard" },
    { id: "pump", name: "Pool pump", parent_id: "pool", location_id: "yard" },
    { id: "stray", name: "Stray", parent_id: null, carried_by: { id: "it1", name: "Loose item" } },
  ],
  ancestors: [
    { id: "house", name: "House", parent_id: null },
    { id: "outdoor", name: "Outdoor & grounds", parent_id: "house" },
  ],
};

test("a position above a place's positions (a via row) has a position's whole tab bar", () => {
  const d = buildDisplay(PLACE_TREE, "positions");
  for (const id of ["house", "outdoor"]) {
    const tree = d.rows.get(id);
    assert.ok(isViaRow(tree), id);
    assert.equal(hasTabBar(tree), false); // as the tree has it: a muted group
    const row = panelRow(tree);
    assert.equal(row.type, "pos");
    assert.equal(row.key, id); // its own id: the tabs read the position's own records
    assert.equal(rowKind(row), "Position");
    assert.equal(hasTabBar(row), true);
    assert.deepEqual(labels(panelTabsFor(row)), labels(panelTabsFor(asset)));
    assert.deepEqual(tabsFor(row).map((t) => t.id), tabsFor({ type: "pos", ref: {} }).map((t) => t.id));
    // On the RCM tab (or any tree-table tab), picking it keeps that tab.
    for (const t of ["rcm", "fmea", "maintenance", "measurements", "models", "reports", "condition"]) {
      assert.equal(shownTab(t, row), t, `${id} ${t}`);
    }
    // The same object each time, so a body reading on the row doesn't read again.
    assert.equal(panelRow(tree), row);
  }
});

test("every other row is itself in the panel; a group made for the arrangement keeps Summary alone", () => {
  const d = buildDisplay(PLACE_TREE, "positions");
  const pool = d.rows.get("pool");
  assert.equal(panelRow(pool), pool);
  assert.equal(hasTabBar(pool), true);
  const loose = d.rows.get("G:loose");
  assert.equal(loose.type, "group");
  assert.equal(isViaRow(loose), false);
  assert.equal(panelRow(loose), loose);
  assert.equal(hasTabBar(loose), false);
  assert.equal(shownTab("rcm", loose), "summary");
  assert.equal(panelRow(null), null);
  // An item: Summary, Monitoring › Readings and History.
  assert.equal(hasTabBar(d.rows.get("it1")), true);
});

test("?tab=missions opens the Missions tab again, after Models (23 Nov 2026); Models keeps its mission rows", () => {
  assert.equal(tabParam("missions"), "missions");
  const ids = TABS.map((t) => t.id);
  assert.equal(ids.indexOf("missions"), ids.indexOf("models") + 1);
  const pos = { type: "pos", ref: {} };
  assert.equal(shownTab(tabParam("missions"), pos), "missions");
  // A product's design position has it too; a location and an item don't.
  assert.ok(tabsFor({ type: "pos", ref: { design: true } }).some((t) => t.id === "missions"));
  assert.ok(!tabsFor({ type: "loc", ref: {} }).some((t) => t.id === "missions"));
  assert.ok(!tabsFor({ type: "item", ref: {} }).some((t) => t.id === "missions"));
});

// A tab that forces the positions tree locks the switch, saying why; every other tab leaves it
// live. The Maintenance tab once forced positions with the switch live, so clicking Locations
// (or Classes) there changed nothing.
test("every tree-table tab locks the arrangement switch, and only those tabs force the positions tree", () => {
  for (const tab of ["rcm", "fmea", "measurements", "models", "missions", "maintenance", "operations"]) {
    assert.ok(TREE_TABLE_TABS.has(tab), tab);
    assert.match(positionsTreeLock(tab), / by position on this tab$/, tab);
    // The line under the tree's title holds about 45 characters at 12 px.
    assert.ok(positionsTreeLock(tab).length <= 45, tab);
  }
  assert.match(positionsTreeLock("maintenance"), /^Tasks are by position/);
  for (const tab of TABS.map((t) => t.id)) {
    const lock = positionsTreeLock(tab);
    assert.equal(!!lock, TREE_TABLE_TABS.has(tab), tab);
    // The arrangement the tree takes and the switch agree: locked means positions; unlocked, the
    // address's choice stands, scoped to one asset or not.
    for (const scoped of [false, true]) {
      const shown = arrangementFor({ param: "locations", rcm: !!lock, scoped });
      assert.equal(shown, lock ? "positions" : "locations", `${tab} scoped=${scoped}`);
    }
  }
  assert.equal(positionsTreeLock("summary"), null);
  assert.equal(positionsTreeLock("history"), null);
});

test("Maintenance › Strategy (12 Dec 2026): beside Tasks for Reliafy Maintenance's operators only, on an asset's positions and places", () => {
  const ops = { operators: true };
  // An operator: Tasks · Strategy; anyone else: Tasks alone, and no Strategy tab of its own either.
  assert.deepEqual(panelTabsFor(asset, ops).find((t) => t.id === "maintenance").views.map((v) => [v.id, v.label]), [["tasks", "Tasks"], ["strategy", "Strategy"]]);
  assert.deepEqual(panelTabsFor(asset).find((t) => t.id === "maintenance").views.map((v) => v.id), ["tasks"]);
  assert.ok(!panelTabsFor(asset).some((t) => t.id === "strategy"));
  assert.deepEqual(labels(panelTabsFor(asset, ops)), labels(panelTabsFor(asset)));
  // A place has it (an empty state: packages are on an asset's positions); an item, a class and a design don't.
  assert.deepEqual(panelTabsFor(loc, ops).find((t) => t.id === "maintenance").views.map((v) => v.id), ["tasks", "strategy"]);
  assert.ok(!panelTabsFor(item, ops).some((t) => t.views.some((v) => v.id === "strategy")));
  assert.deepEqual(panelTabsFor(product, ops).find((t) => t.id === "maintenance").views.map((v) => v.id), ["tasks"]);
  // Its address is a tab of its own (?tab=strategy), so it survives a reload and can be linked.
  assert.equal(tabParam("strategy"), "strategy");
  assert.deepEqual(viewTarget(asset, "maintenance", "strategy", ops), { tab: "strategy", mview: null });
  assert.deepEqual(viewTarget(asset, "maintenance", null, ops), { tab: "maintenance", mview: null });
  assert.deepEqual(panelView("strategy", asset, ops), { tab: "maintenance", view: "strategy" });
  assert.deepEqual(panelView("maintenance", asset, ops), { tab: "maintenance", view: "tasks" });
  // Not an operator: the address opens the row's Summary.
  assert.deepEqual(panelView("strategy", asset), { tab: "summary", view: "summary" });
  assert.equal(viewTarget(asset, "maintenance", "strategy").tab, "maintenance");
  // Words that send you there; Tasks is still just "Maintenance" (the one view everyone has).
  assert.equal(tabPlace("strategy"), "Maintenance › Strategy");
  assert.equal(tabPlace("maintenance"), "Maintenance");
  // Old addresses still open Tasks.
  assert.deepEqual(panelView(tabParam("lsa"), asset, ops), { tab: "maintenance", view: "tasks" });
});

test("Assets says which tab was asked for, and where one that only a class has is", () => {
  assert.equal(pickAssetText(""), "Pick an asset to open it in the Explorer. Each asset opens on its own.");
  assert.equal(pickAssetText("arrange=positions&tab=rcm"), "Pick an asset to open it in the Explorer, on its RCM tab.");
  // Under the name the tab has there: a failure report is on History.
  assert.equal(pickAssetText("arrange=positions&tab=reports"), "Pick an asset to open it in the Explorer, on its History tab.");
  assert.equal(pickAssetText("arrange=classes&tab=spares"), "Pick an asset to open it in the Explorer. Spares is a tab on an item class: "
    + "arrange the asset by Classes and pick one. To size spares from a saved life, use Forecasts.");
  assert.equal(pickAssetText("tab=nope"), pickAssetText(null));
});
