// The tree and failure reports alone (Derryn, 12 Dec 2026): an account without the rest of
// Maintenance sees Summary and Failure reports, Positions and Locations, and no event log or export.
import test from "node:test";
import assert from "node:assert/strict";
import { setExplorerCmms, shownTab, tabParam, tabsFor } from "./explorerTabs.js";
import { arrangementOf, arrangementsOffered } from "./assetTree.js";
import { summaryActions } from "./treeRowMenu.js";

const pos = { type: "pos", key: "p1", ref: { name: "Pump" }, kids: [] };

test("without the rest of Maintenance: Summary and Failure reports only", () => {
  try {
    setExplorerCmms(false);
    assert.deepEqual(tabsFor(pos).map((t) => t.id), ["summary", "reports"]);
    assert.equal(tabParam("rcm"), "summary");
    assert.equal(tabParam("reports"), "reports");
    assert.equal(shownTab("maintenance", pos), "summary");
    assert.deepEqual(arrangementsOffered().map((a) => a.value), ["positions", "locations"]);
    assert.equal(arrangementOf("classes", null), "positions");
    const ids = summaryActions(pos, { mode: "positions" }).map((a) => a.id);
    assert.ok(ids.includes("report-new") && ids.includes("tree-new"));
    assert.ok(!ids.includes("event-log") && !ids.includes("tree-export"));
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
