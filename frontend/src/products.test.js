import { test } from "node:test";
import assert from "node:assert/strict";
import {
  buildItems, buildProblem, builtText, designActions, explorerHere, hoursText, isDesignScope, itemTreePath, productViewPath, productPath,
  itemsBuiltText, productRbds, productTab, productTreeIds, scopeTree, serialsOf, serialsText,
} from "./products.js";

// A plant, a product's design (d…) and an item's tree built from it (b…).
const positions = [
  { id: "plant", name: "Plant" }, { id: "pump", name: "Pump", parent_id: "plant" },
  { id: "d", name: "Quad", design: { rev: "C" } }, { id: "d1", name: "Propulsion", parent_id: "d" },
  { id: "d2", name: "Motor 1", parent_id: "d1" },
  { id: "b", name: "Quad · 0007", design_position_id: "d", built_from: { product_id: "d" } },
  { id: "b1", name: "Propulsion", parent_id: "b", design_position_id: "d1" },
];
const data = { positions, locations: [] };

test("the product page is the Explorer on its design: the earlier page tabs land on the Summary", () => {
  assert.equal(productTab(null), null);
  // The tree's Parts tab is hidden for now: the parts list is on the product's Summary.
  assert.equal(productTab("parts"), null);
  assert.equal(productTab("items"), null);
  assert.equal(productTab("rcm"), null);
  assert.equal(productPath("p 1"), "/products/p%201");
  assert.equal(productPath("p1", "parts"), "/products/p1");
  assert.equal(productPath("p1", "reports"), "/products/p1");
  assert.equal(productPath("p1", "structure"), "/products/p1");
  assert.equal(productViewPath("p 1"), "/products/p%201?view=fmea&sel=p%201");
  assert.equal(productViewPath("p 1", "rcm"), "/products/p%201?view=rcm&sel=p%201");
});

test("designs and built trees are left out of the whole Explorer, and shown alone when scoped", () => {
  assert.deepEqual([...productTreeIds(positions)].sort(), ["b", "b1", "d", "d1", "d2"]);
  assert.deepEqual(scopeTree(data).positions.map((p) => p.id), ["plant", "pump"]);
  assert.deepEqual(scopeTree(data, "d").positions.map((p) => p.id), ["d", "d1", "d2"]);
  // A design's positions are marked as a design's (the top already is); a built tree's aren't.
  assert.deepEqual(scopeTree(data, "d").positions.map((p) => !!(p.design || p.in_design)), [true, true, true]);
  assert.ok(!scopeTree(data, "b").positions.some((p) => p.in_design));
  assert.ok(!scopeTree(data).positions.some((p) => p.in_design));
  assert.deepEqual(scopeTree(data, "b").positions.map((p) => p.id), ["b", "b1"]);
  assert.deepEqual(scopeTree(data, "gone").positions, []);
  const plain = { positions: positions.slice(0, 2) };
  assert.equal(scopeTree(plain), plain); // nothing to leave out: the same read
  assert.equal(scopeTree(null), null);
});

test("a build takes one serial, several one per line, or a run with its zeros kept", () => {
  assert.deepEqual(serialsOf(" 0010 "), ["0010"]);
  assert.deepEqual(serialsOf("ET4-001 to ET4-004"), ["ET4-001", "ET4-002", "ET4-003", "ET4-004"]);
  assert.deepEqual(serialsOf("ET4-098 to 101"), ["ET4-098", "ET4-099", "ET4-100", "ET4-101"]);
  assert.deepEqual(serialsOf("A1\nB2, A1;C3\n"), ["A1", "B2", "C3"]);
  // Not a run: another prefix, or backwards. It's one serial, as typed.
  assert.deepEqual(serialsOf("AB-1 to CD-4"), ["AB-1 to CD-4"]);
  assert.deepEqual(serialsOf("0015 to 0010"), ["0015 to 0010"]);
  assert.equal(buildProblem("1 to 51"), "At most 50 at a time.");
  assert.equal(buildProblem("1 to 50"), null);
  const counts = { positions: 4 };
  assert.equal(builtText({ name: "Tug · 1", serial: "1", serials: ["1"], counts }), "Built Tug · 1: 4 positions, with the item (serial 1) fitted at the top.");
  assert.equal(builtText({ serials: ["T1", "T2", "T3"], counts }), "Built 3 items (T1, T2 and T3): 4 positions each, with the item fitted at the top.");
  assert.equal(serialsText(serialsOf("1 to 9")), "1, 2, … and 9");
});

test("on a design no failure report is filed", () => {
  assert.equal(isDesignScope(scopeTree(data, "d"), "d"), true);
  assert.equal(isDesignScope(scopeTree(data, "b"), "b"), false);
  assert.equal(isDesignScope(data, null), false);
  const actions = [{ id: "tree-new" }, { id: "report-new" }, { id: "tree-rename" }];
  assert.deepEqual(designActions(actions, true).map((a) => a.id), ["tree-new", "tree-rename"]);
  assert.equal(designActions(actions, false), actions);
});

test("the product's own row offers Build an item…, first; the rows inside don't", () => {
  const actions = [{ id: "tree-new" }, { id: "report-new" }, { id: "tree-rename" }];
  const product = { type: "pos", key: "d", ref: { design: true } };
  const inside = { type: "pos", key: "d1", ref: { in_design: true } };
  assert.deepEqual(designActions(actions, true, { row: product }).map((a) => a.id), ["build-item", "design-apply", "design-revise", "tree-new", "tree-rename"]);
  assert.equal(designActions(actions, true, { row: product })[0].label, "Build an item…");
  assert.deepEqual(designActions(actions, true, { row: inside }).map((a) => a.id), ["tree-new", "tree-rename"]);
  // View only: there, greyed with the reason.
  const greyed = designActions(actions, true, { row: product, viewOnly: "View only." })[0];
  assert.deepEqual([greyed.id, greyed.disabled, greyed.reason], ["build-item", true, "View only."]);
  // The tabs with a short menu of their own offer it alone.
  assert.deepEqual(buildItems(true, { row: product }).map((a) => a.id), ["build-item"]);
  assert.deepEqual(buildItems(true, { row: product, viewOnly: "View only." })[0].reason, "View only.");
  assert.deepEqual([buildItems(true, { row: inside }), buildItems(false, { row: product })], [[], []]);
  // Not a design (an item's tree): never.
  assert.equal(designActions(actions, false, { row: product }), actions);
});

test("an item's tree is the Explorer scoped to it", () => {
  assert.equal(itemTreePath("t1"), "/asset-register/explorer?arrange=positions&root=t1");
  assert.equal(itemTreePath("t1", "b5"), "/asset-register/explorer?arrange=positions&root=t1&sel=b5");
});

test("words: hours with their unit, a serial needed", () => {
  assert.equal(hoursText({ value: 212, unit: "hours" }), "212 hours");
  assert.equal(hoursText({ value: 1234.56, unit: "h" }), "1,234.6 h");
  assert.equal(hoursText(null), "—");
  assert.equal(buildProblem("  "), "Give the item's serial number.");
  assert.equal(buildProblem("0010"), null);
  // FLT-J02: Check is greyed until a date is set or Date unknown ticked, and now says so beside it.
  assert.equal(buildProblem("0010", { dated: false }), "Say when it was built, or tick Date unknown.");
  assert.equal(buildProblem("", { dated: false }), "Give the item's serial number, and say when it was built or tick Date unknown.");
  assert.equal(buildProblem("0010", { dated: true }), null);
});

test("a product's RBDs: made from its structure, or named after it", () => {
  const rbds = [
    { id: "1", name: "Quad (from Maintenance)" }, { id: "2", name: "Quad: flight-critical RBD" },
    { id: "3", name: "Quadruple pumps" }, { id: "4", name: "Quad" }, { id: "5", name: "Pump train" },
  ];
  assert.deepEqual(productRbds({ name: "Quad" }, rbds).map((r) => r.id), ["1", "2", "4"]);
  assert.deepEqual(productRbds(null, rbds), []);
});

test("a product's layout (design locations) and a built item's copies stay off the whole Explorer and show on their own tree", () => {
  const locations = [
    { id: "site", name: "Site", parent_id: null },
    { id: "arm", name: "Forward left arm", parent_id: null, design_of: "d" },
    { id: "bay", name: "Battery bay", parent_id: "arm", design_of: "d" },
    { id: "barm", name: "Forward left arm", parent_id: null, carried_by: "b" },
  ];
  const all = { positions, locations };
  assert.deepEqual(scopeTree(all).locations.map((l) => l.id), ["site"]);
  const design = scopeTree(all, "d");
  assert.deepEqual(design.locations.map((l) => l.id), ["arm", "bay"]);
  assert.ok(design.locations.every((l) => l.in_design));
  assert.deepEqual(design.scope, { kind: "design", id: "d", name: "Quad" });
  const built = scopeTree(all, "b");
  assert.deepEqual(built.locations.map((l) => l.id), ["barm"]);
  assert.ok(!built.locations.some((l) => l.in_design));
  assert.equal(built.scope.kind, "unit");
  assert.deepEqual(scopeTree(all, "gone").locations, []);
  assert.equal(scopeTree(all).scope, undefined);
});

test("a product's own row offers Build an item… first, greyed when view only; never a Make this my own…", () => {
  const actions = [{ id: "tree-new" }];
  // A copy of the withdrawn sample still flagged (sample) reads like any other product.
  const flagged = { type: "pos", key: "d", ref: { name: "Survey rig (sample)", design: { rev: "C", sample: true } } };
  const own = { type: "pos", key: "d", ref: { name: "Survey rig", design: { rev: "C" } } };
  assert.deepEqual(designActions(actions, true, { row: flagged }).map((a) => a.id), ["build-item", "design-apply", "design-revise", "tree-new"]);
  assert.deepEqual(designActions(actions, true, { row: own }).map((a) => a.id), ["build-item", "design-apply", "design-revise", "tree-new"]);
  // Inside the design (not the product's own row): never.
  assert.deepEqual(designActions(actions, true, { row: { type: "pos", ref: { in_design: true } } }).map((a) => a.id), ["tree-new"]);
  const greyed = designActions(actions, true, { row: own, viewOnly: "View only" })[0];
  assert.equal(greyed.disabled, true);
  assert.equal(greyed.reason, "View only");
});

test("a link to another row or tab stays on the tree being looked at", () => {
  // A product's page: its own address, the tab as ?view=.
  assert.equal(explorerHere("/products/d", "?view=rcm&sel=x", { sel: "p1", tab: "lsa", task: "t1" }),
    "/products/d?sel=p1&view=lsa&task=t1");
  // An item's tree keeps its root.
  assert.equal(explorerHere("/asset-register/explorer", "?arrange=positions&root=b&tab=rcm", { tab: "lsa", sel: "p1" }),
    "/asset-register/explorer?arrange=positions&root=b&tab=lsa&sel=p1");
  // Elsewhere: the Explorer by positions.
  assert.equal(explorerHere("/asset-register/explorer", "?tab=rcm", { sel: "k", tab: "lsa", task: "t" }),
    "/asset-register/explorer?arrange=positions&sel=k&tab=lsa&task=t");
});

test("Items built says how many of the part weren't built from the design", () => {
  assert.equal(itemsBuiltText(0, 0), "0 items");
  assert.equal(itemsBuiltText(3, 3), "3 items");
  assert.equal(itemsBuiltText(0, 4), "0 built from this design · 4 more items of its part");
  assert.equal(itemsBuiltText(1, 3), "1 built from this design · 2 more items of its part");
});

test("FLT-J02: Build an item's greyed Check names its reason in the footer", async () => {
  const { readFileSync } = await import("node:fs");
  const src = readFileSync(new URL("./components/ProductPanels.jsx", import.meta.url), "utf8");
  assert.match(src, /const problem = buildProblem\(serial, \{ dated: unknown \|\| !!onText \}\);/);
  assert.match(src, /canSubmit=\{!problem\} missing=\{problem\}/);
});
