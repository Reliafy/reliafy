import test from "node:test";
import assert from "node:assert/strict";
import {
  ALL_STORES, LABEL_SIZES, MAX_LABELS, labelLayout, labelMatches, labelSize, labelsPath, printText, scanAddress, scannedPage, sheetsOf, shelfId, shelfLabels,
  signInPath, sizeFor, tickedFirst, treeLabels,
} from "./labels.js";

const TREE = {
  locations: [{ id: "site", name: "Site" }, { id: "shed", name: "Pump shed", parent_id: "site" }],
  positions: [
    { id: "pump", name: "Pump", tag: "P-101", item: { id: "i1", name: "Grundfos", serial: "S1" } },
    { id: "seal", name: "Seal", parent_id: "pump" }, { id: "motor", name: "Motor", tag: "Motor", parent_id: "pump" },
  ],
  spares: [{ id: "i2", name: "Spare motor", serial: "" }], unhomed: [{ id: "i3", name: "Old valve", serial: "V9" }],
};

test("a label's address has an id in it and nothing else", () => {
  assert.equal(scanAddress("https://app.example.com/", "0a1b"), "https://app.example.com/a/0a1b");
  assert.equal(shelfId("0123456789abcdef", "fedcba9876543210"), "0123456789ab-fedcba987654");
});

test("signed out, somebody who scanned one comes back to it; every other page is as it was", () => {
  assert.equal(signInPath("/a/0a1b"), "/login?next=%2Fa%2F0a1b");
  assert.equal(signInPath("/a/0a1b/"), "/login?next=%2Fa%2F0a1b%2F");
  for (const p of ["/maintenance/work-orders", "/a", "/a/", "/a/b/c", "/agent", "", null]) assert.equal(signInPath(p), "/login", String(p));
});

test("it opens the page of what it's on", () => {
  assert.equal(scannedPage({ kind: "position", id: "p" }), "/asset-register/positions/p");
  assert.equal(scannedPage({ kind: "item", id: "i" }), "/asset-register/items/i");
  assert.equal(scannedPage({ kind: "location", id: "l" }), "/asset-register/locations/l");
  assert.equal(scannedPage({ kind: "stock", id: "stock-x", part_id: "part", location_id: "l" }), "/asset-register/parts/part");
});

test("the page that prints them says what it was opened on", () => {
  assert.equal(labelsPath(), "/asset-register/labels");
  assert.equal(labelsPath({ inside: "p1" }), "/asset-register/labels?inside=p1");
  assert.equal(labelsPath({ inside: "p1", only: true }), "/asset-register/labels?inside=p1&only=1");
  assert.equal(labelsPath({ item: "i1" }), "/asset-register/labels?item=i1");
  assert.equal(labelsPath({ store: "s1" }), "/asset-register/labels?store=s1");
});

test("the A4 sheets fit the paper", () => {
  for (const s of LABEL_SIZES.filter((x) => !x.one)) {
    assert.equal(s.across * s.down, Number(s.value));
    assert.ok(s.across * s.w + (s.across - 1) * s.gap <= 210, s.label);
    assert.ok(s.down * s.h <= 297, s.label);
  }
  assert.equal(labelSize("nonsense").value, "21");
});

test("a label printer's size is said in mm, and has to be one that can be printed", () => {
  assert.deepEqual([sizeFor("one", { w: 100, h: 50 }).w, sizeFor("one", { w: 100, h: 50 }).across], [100, 1]);
  for (const bad of [{ w: 0, h: 50 }, { w: 100, h: NaN }, { w: 100, h: 5000 }, {}]) assert.equal(sizeFor("one", bad), null);
  assert.equal(sizeFor("8", {}).w, 99.1);
});

test("sheets are filled in order, after the labels already used", () => {
  const size = labelSize("8");
  assert.deepEqual(sheetsOf([], size), []);
  assert.deepEqual(sheetsOf([1, 2, 3, 4, 5, 6, 7, 8, 9], size).map((s) => s.length), [8, 1]);
  assert.deepEqual(sheetsOf([1, 2], size, 7), [[null, null, null, null, null, null, null, 1], [2]]);
  for (const odd of [-3, NaN]) assert.deepEqual(sheetsOf([1], size, odd), [[1]]);
  assert.equal(sheetsOf([1], size, 99)[0].length, 8); // never a whole sheet of nothing
  assert.deepEqual(sheetsOf([1, 2], sizeFor("one", { w: 60, h: 40 }), 3), [[1], [2]]);
  assert.equal(printText(9, 2, size), "9 labels on 2 sheets.");
  assert.equal(printText(1, 1, sizeFor("one", { w: 60, h: 40 })), "1 label, one to a page.");
  assert.match(printText(0, 0, size), /Tick/);
});

test("the code and the words fit in every size, and the code is big enough for a phone", () => {
  const shapes = [...LABEL_SIZES.filter((s) => !s.one), { w: 100, h: 50 }, { w: 50, h: 100 }, { w: 40, h: 40 }, { w: 300, h: 20 }, { w: 20, h: 20 }];
  for (const s of shapes) {
    const at = labelLayout(s);
    const words = at.beside ? s.w - at.code - 3 * at.pad : s.h - at.code - 3 * at.pad;
    assert.ok(at.code + 2 * at.pad <= (at.beside ? s.h : s.w) + 1e-9, `${s.w}×${s.h}: the code`);
    assert.ok(words > at.name, `${s.w}×${s.h}: room for a line of words`);
  }
  // 41 squares and a margin of 4 each side (qr.test.js): at least 0.6 mm a square on the sheets.
  for (const s of LABEL_SIZES.filter((x) => !x.one)) assert.ok(labelLayout(s).code / 49 >= 0.6, s.label);
});

test("everything in a branch, in the tree's order, with its tag or serial", () => {
  assert.deepEqual(treeLabels(TREE).map((l) => [l.group, l.name, l.code, l.depth]), [
    ["Places", "Site", "", 0], ["Places", "Pump shed", "", 1],
    ["Assets", "Pump", "P-101", 0], ["Assets", "Motor", "", 1], ["Assets", "Seal", "", 1],
    ["Items", "Grundfos", "S1", 0], ["Items", "Old valve", "V9", 0], ["Items", "Spare motor", "", 0],
  ]);
  assert.deepEqual(treeLabels(null), []);
});

test("what's ticked to start with: the branch without its items, one alone when it's asked for, nothing of the whole register", () => {
  const all = treeLabels(TREE);
  assert.deepEqual([...tickedFirst(all, { inside: "pump" })], ["site", "shed", "pump", "motor", "seal"]);
  assert.deepEqual([...tickedFirst(all, { inside: "pump", only: true })], ["pump"]);
  assert.deepEqual([...tickedFirst(all.slice(-1), { item: "i2" })], ["i2"]);
  assert.equal(tickedFirst(all, {}).size, 0);
  const many = Array.from({ length: MAX_LABELS + 5 }, (_, i) => ({ id: `p${i}`, group: "Assets" }));
  assert.equal(tickedFirst(many, { inside: "x" }).size, MAX_LABELS);
});

test("a store's shelves, by shelf, each part once for each store", () => {
  const part = (n, name) => ({ id: `${n}`.repeat(12) + "more", part_number: `N-${n}`, name });
  const at = (id, name) => ({ id: `${id}`.repeat(12) + "more", name });
  const rows = [
    { part: part(1, "Bearing"), location: at("a", "Main store"), shelf: "B10" }, { part: part(2, "Seal"), location: at("a", "Main store"), shelf: "B2" },
    { part: part(1, "Bearing"), location: at("b", "Van"), shelf: "" }, { part: part(3, "Belt"), location: null, shelf: "" },
  ];
  assert.deepEqual(shelfLabels(rows, at("a").id).map((l) => [l.name, l.code]), [["Seal", "N-2 · shelf B2"], ["Bearing", "N-1 · shelf B10"]]);
  assert.deepEqual(shelfLabels(rows, ALL_STORES).map((l) => [l.group, l.name, l.id]), [
    ["Main store", "Seal", "222222222222-aaaaaaaaaaaa"], ["Main store", "Bearing", "111111111111-aaaaaaaaaaaa"], ["Van", "Bearing", "111111111111-bbbbbbbbbbbb"]]);
});

test("found by any of its words", () => {
  const l = { name: "Pump", code: "P-101", group: "Assets" };
  assert.ok(labelMatches(l, "p-101 pump") && labelMatches(l, ""));
  assert.ok(!labelMatches(l, "motor"));
});
