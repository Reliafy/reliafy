// The tree and failure reports alone (Derryn, 12 Dec 2026): an account without the rest of
// Maintenance sees Summary and Failure reports, Positions and Locations, and no event log. The tree's
// export and FME(C)A scoring came with it on 22 Dec 2026: the FME(C)A tab with nothing of the RCM's.
import test from "node:test";
import assert from "node:assert/strict";
import { setExplorerCmms, shownTab, tabParam, tabsFor } from "./explorerTabs.js";
import { arrangementOf, arrangementsOffered } from "./assetTree.js";
import { summaryActions } from "./treeRowMenu.js";
import { rowActions as fmeaRowActions } from "./explorerFmea.js";
import { columnsOffered, tableCols, usualCols } from "./fmeaWorksheet.js";
import { featureList, searchFeatures } from "./globalSearch.js";
import { EXPORT_HEADER, FMEA_HEADER, positionRcmCsv } from "./rcmImport.js";

const pos = { type: "pos", key: "p1", ref: { name: "Pump" }, kids: [] };

test("without the rest of Maintenance: Summary, FME(C)A and Failure reports only", () => {
  try {
    setExplorerCmms(false);
    assert.deepEqual(tabsFor(pos).map((t) => t.id).sort(), ["fmea", "reports", "summary"]);
    assert.deepEqual(tabsFor({ ...pos, type: "loc" }).map((t) => t.id).sort(), ["fmea", "reports", "summary"]);
    assert.equal(tabParam("rcm"), "summary");
    assert.equal(tabParam("reports"), "reports");
    assert.equal(shownTab("maintenance", pos), "summary");
    assert.deepEqual(arrangementsOffered().map((a) => a.value), ["positions", "locations"]);
    assert.equal(arrangementOf("classes", null), "positions");
    const ids = summaryActions(pos, { mode: "positions" }).map((a) => a.id);
    assert.ok(ids.includes("report-new") && ids.includes("tree-new"));
    assert.ok(!ids.includes("event-log") && ids.includes("tree-export"));
  } finally {
    setExplorerCmms(true);
  }
});

test("with it (the default): every tab, arrangement and action as before", () => {
  assert.ok(tabsFor(pos).some((t) => t.id === "rcm"));
  assert.equal(tabParam("rcm"), "rcm");
  assert.ok(arrangementsOffered().some((a) => a.value === "classes"));
  assert.ok(summaryActions(pos, { mode: "positions" }).some((a) => a.id === "event-log"));
});

// What the FME(C)A tab shows, as one string: its columns' names and tooltips, and its row menus.
const tabWords = () => JSON.stringify([columnsOffered().map((c) => [c.label, c.title]),
  ["pos", "fn", "mode", "unassigned"].map((type) => fmeaRowActions({ type, key: "k", ref: {}, kids: [] }))]);
const RCM_WORDS = /RCM|decision|\btask|package|standard|functional failure|import worksheet/i;

test("the FME(C)A tab without the rest of Maintenance names nothing of the RCM's", () => {
  assert.match(tabWords(), RCM_WORDS); // with it, as before
  try {
    setExplorerCmms(false);
    assert.doesNotMatch(tabWords(), RCM_WORDS);
    const ids = ["failure", "consequence", "decision", "task"];
    // Not even columns kept from before (this browser's Columns menu).
    for (const cols of [usualCols({ wide: true }), tableCols({ colsChosen: true, cols: [...ids, "severity"] })]) {
      assert.ok(cols.includes("severity") && !cols.some((c) => ids.includes(c)));
    }
  } finally {
    setExplorerCmms(true);
  }
});

test("its CSV has the FME(C)A's columns alone", () => {
  const mode = { id: "m", text: "Seal leaks", severity: 7, occurrence: 4, detection: 5, rpn: 140, ap: "M", effects: "Leaks", decision: null, tasks: [] };
  const sheet = { positions: [{ id: "p", name: "Pump", depth: 0, functions: [{ id: "f", text: "Pump water", standards: [], failures: [], modes: [mode] }], unassigned: [] }] };
  const [head, row] = positionRcmCsv({ ...sheet, fmea_only: true }).trim().split(/\r?\n/).map((l) => l.split(","));
  assert.deepEqual(head, ["Position", "Function", "Functional failure", "Failure mode", "Effects", ...FMEA_HEADER]);
  assert.equal(row[head.indexOf("RPN")], "140");
  assert.equal(positionRcmCsv(sheet).split(/\r?\n/)[0].split(",").length, EXPORT_HEADER.length);
});

test("search finds the tab by FMEA, FMECA and criticality with the asset tree alone, and no other Maintenance tab", () => {
  const features = featureList({ live: [], has: { tree: true } });
  for (const q of ["FMEA", "FMECA", "criticality"]) assert.equal(searchFeatures(features, q).results[0]?.id, "tab:fmea", q);
  assert.deepEqual(features.map((f) => f.id).filter((id) => id.startsWith("tab:")).sort(), ["tab:fmea", "tab:reports"]);
});
