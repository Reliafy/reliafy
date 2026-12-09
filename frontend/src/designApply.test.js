import test from "node:test";
import assert from "node:assert/strict";
import {
  APPLY_DESIGN, NEW_REVISION, applyLabel, applyProblem, behindText, countRows, defaultChanges, defaultItems,
  followRows, kindText, notOfferedReasons, notOfferedText, whereWhat,
} from "./designApply.js";
import { isAdd } from "./menuStandard.js";

test("the menu items: Apply is contextual, New revision isn't an add", () => {
  assert.equal(APPLY_DESIGN.label, "Apply to built items…");
  assert.equal(isAdd(NEW_REVISION), false);
});

test("ticked when the pane opens: the server's defaults, and the items with something to apply", () => {
  const changes = [{ key: "a", default: true }, { key: "b", default: false }];
  assert.deepEqual([...defaultChanges(changes)], ["a"]);
  const items = [{ top_position_id: "t1", applies: 3 }, { top_position_id: "t2", applies: 0 }];
  assert.deepEqual([...defaultItems(items)], ["t1"]);
  assert.deepEqual([...defaultItems(items, "t2")], ["t2"]);
  assert.deepEqual([...defaultItems(items, "gone")], ["t1"]);
});

test("why Check and Apply are greyed", () => {
  assert.equal(applyProblem({ items: 0, changes: 2, rev: "C" }), "Tick the items to apply it to.");
  assert.equal(applyProblem({ items: 2, changes: 0, rev: "C", sameRev: true }), "Tick a change, or give them a new revision.");
  assert.equal(applyProblem({ items: 2, changes: 0, rev: "D", sameRev: false }), null);
  assert.equal(applyProblem({ items: 2, changes: 1, rev: "", sameRev: false }), "Give the revision to mark them with.");
  assert.equal(applyLabel(7), "Apply to 7 items");
  assert.equal(applyLabel(1), "Apply to 1 item");
});

test("the dry run's counts are labelled numbers", () => {
  const rows = countRows({ items: 7, positions_added: 7, tasks_changed: 7, models_linked: 0, skipped: 3 });
  assert.deepEqual(rows.map((r) => [r.label, r.value]),
    [["Items", "7"], ["Positions added", "7"], ["Tasks changed", "7"], ["Skipped", "3"]]);
});

test("words: kinds, behind, where, not offered", () => {
  assert.equal(kindText("task_changed"), "~ Task");
  assert.equal(kindText("position_removed"), "− Position");
  assert.equal(behindText(3), "3 changes");
  assert.equal(behindText(1), "1 change");
  assert.equal(behindText(0), "—");
  assert.equal(whereWhat({ where: "Seal system", what: "Weibull (seal)" }), "Seal system › Weibull (seal)");
  const row = { what: "Cooling jacket", items: 7, reasons: [{ serial: "SN-1041", reason: "Has 2 failure reports" }] };
  assert.equal(notOfferedText(row), "Cooling jacket on 7 items");
  assert.equal(notOfferedReasons(row), "SN-1041: Has 2 failure reports");
});

test("follow the design again: the copy beside the design's", () => {
  const rows = followRows({ kind: "task", mine: { name: "Lube", interval: 2, unit: "months" },
    design: { name: "Lube", interval: 6, unit: "months" } });
  assert.deepEqual(rows, [["Name", "Lube", "Lube"], ["How often", "every 2 months", "every 6 months"]]);
  assert.deepEqual(followRows({ kind: "group", mine: { name: "Ours", k: 1, members: 2 }, design: { name: "Set", k: 1, members: 2 } })[1],
    ["Needed", "1 of 2 · active", "1 of 2 · active"]);
  assert.deepEqual(followRows(null), []);
});
