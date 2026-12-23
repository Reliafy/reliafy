// Run with: node --test src/
// What a task or work order is on: a position, an item or a location.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  actionKinds, closeActionBlocker, closeActionKind, closeTarget, defaultCloseKind, defaultFailed, followUpText, foundFailedText, itemAtText, newItemBody, replaceReason, replaceRecordText, subjectApiPath, subjectBadge, subjectPath, taskUnits, whileStoredText,
} from "./maintenanceSubjects.js";

test("each subject has its own page and API path", () => {
  assert.equal(subjectPath({ kind: "item", id: "i1" }), "/asset-register/items/i1");
  assert.equal(subjectPath({ kind: "location", id: "l1" }), "/asset-register/locations/l1");
  assert.equal(subjectPath({ kind: "position", id: "p1" }), "/asset-register/positions/p1");
  assert.equal(subjectPath(null), null);
  assert.equal(subjectApiPath({ kind: "item", id: "i1" }, "tasks"), "/api/maintenance/items/i1/tasks");
  assert.equal(subjectApiPath({ kind: "location", id: "l1" }, "tasks"), "/api/maintenance/locations/l1/tasks");
});

test("a location's task goes by the calendar only", () => {
  assert.deepEqual(taskUnits("location"), ["days", "weeks", "months", "years"]);
  assert.ok(taskUnits("item").includes("hours") && taskUnits("position").includes("cycles"));
});

test("only what isn't a position is marked", () => {
  assert.equal(subjectBadge({ kind: "position" }), "");
  assert.equal(subjectBadge({ kind: "item" }), "item");
  assert.equal(subjectBadge(null), "");
});

test("an item's work says where the item is now", () => {
  assert.equal(itemAtText({ how: "fitted", position: { name: "Truck B" }, location: { display: "Site › Yard" } }),
    "fitted to Truck B (Site › Yard)");
  assert.equal(itemAtText({ how: "fitted", position: { name: "Truck B" }, location: null }), "fitted to Truck B");
  assert.equal(itemAtText({ how: "placed", position: null, location: { name: "Store", display: "Store" } }), "in Store");
  assert.equal(itemAtText({ how: "last_at", position: null, location: { name: "Area 1" } }), "last at Area 1");
  assert.equal(itemAtText(null), "");
});

test("an item's task says what happens in store", () => {
  assert.equal(whileStoredText({ subject: { kind: "item" }, unit: "months", while_stored: "pause" }), "pauses while in store");
  assert.equal(whileStoredText({ subject: { kind: "item" }, unit: "months", while_stored: "run" }), "keeps running in store");
  assert.equal(whileStoredText({ subject: { kind: "position" } }), "");
  // By use only, a store makes no difference.
  assert.equal(whileStoredText({ subject: { kind: "item" }, unit: "hours", while_stored: "run" }), "");
  assert.equal(whileStoredText({ subject: { kind: "item" }, unit: "hours", also_interval: 2, also_unit: "years",
    while_stored: "pause" }), "pauses while in store");
});

test("a replacement is offered only where it can be recorded", () => {
  const kinds = [{ id: "replace" }, { id: "repair" }];
  assert.deepEqual(actionKinds(kinds, { can_replace: false }), [{ id: "repair" }]);
  assert.deepEqual(actionKinds(kinds, { can_replace: true }), kinds);
  assert.deepEqual(actionKinds(kinds, {}), kinds);
});

test("a close form starts from what the work order's task is", () => {
  const pos = { can_replace: true, subject: { kind: "position" } };
  // A weekly pH check (on condition) or a failure-finding test: checked, nothing replaced.
  assert.equal(defaultCloseKind({ ...pos, task: { id: "t", outcome: "on_condition" } }), "checked");
  assert.equal(defaultCloseKind({ ...pos, task: { id: "t", outcome: "failure_finding" } }), "checked");
  // A task that asks for a reading (its tool reads a point) is a check too.
  assert.equal(defaultCloseKind({ ...pos, task: { id: "t" }, reading_points: [{ task_id: "t", why: ["tool"] }] }), "checked");
  // A setting where it is doesn't make the task a check.
  assert.equal(defaultCloseKind({ ...pos, task: { id: "t" }, reading_points: [{ task_id: "t", why: ["setting"] }] }), "replace");
  // A fixed-interval replacement: replaced.
  assert.equal(defaultCloseKind({ ...pos, task: { id: "t", outcome: "fixed_interval" } }), "replace");
  // A package of checks only: checked; a replacement among them: replaced.
  assert.equal(defaultCloseKind({ ...pos, tasks: [{ outcome: "on_condition" }, { outcome: "failure_finding" }] }), "checked");
  assert.equal(defaultCloseKind({ ...pos, tasks: [{ outcome: "on_condition" }, { outcome: "fixed_interval" }] }), "replace");
  // No task: as before (a replacement at a position, a repair elsewhere); rounds and inspections inspect.
  assert.equal(defaultCloseKind(pos), "replace");
  assert.equal(defaultCloseKind({ can_replace: false, subject: { kind: "item" } }), "repair");
  assert.equal(defaultCloseKind({ subject: { kind: "location" }, can_replace: false }), "inspect");
  assert.equal(defaultCloseKind({ ...pos, type: "inspection", task: { outcome: "fixed_interval" } }), "inspect");
});

test("checked, nothing done is sent as an inspection that found it OK", () => {
  assert.deepEqual(closeActionKind("checked"), { kind: "inspect", finding: "ok" });
  assert.deepEqual(closeActionKind("replace"), { kind: "replace" });
});

test("a breakdown's close starts at nothing: the person says what was done and whether it failed", () => {
  const fitted = { fitted: { item: { name: "Pump P1" } }, subject: { kind: "position", name: "Pump 3" } };
  const breakdown = { ...fitted, type: "corrective" };
  // No preset action and no preset answer: a hurried close can't record a failure nobody saw.
  assert.equal(defaultCloseKind(breakdown), "");
  assert.equal(defaultCloseKind({ ...breakdown, task: { id: "t", outcome: "fixed_interval" } }), "");
  assert.equal(defaultFailed(breakdown), null);
  assert.match(replaceRecordText({ failed: null }, breakdown), /^Say whether it failed: a failure ends Pump P1's time at Pump 3 as failed/);
  // The Close button says what's missing, in order.
  assert.equal(closeActionBlocker({ kind: "" }), "Choose what was done");
  assert.equal(closeActionBlocker({ kind: "replace", failed: null }), "Say whether it failed");
  assert.equal(closeActionBlocker({ kind: "replace", failed: null }, { atPosition: false }), "");
  assert.equal(closeActionBlocker({ kind: "replace", failed: true }, { modeReady: false }), "Name the new failure mode");
  assert.equal(closeActionBlocker({ kind: "replace", failed: true }), "");
  assert.equal(closeActionBlocker({ kind: "replace", failed: false }), "");
  assert.equal(closeActionBlocker({ kind: "checked" }), "");
  // Once answered "Yes, it failed", it records a failure (c = 0 in the life data).
  assert.equal(replaceReason({ kind: "replace", failed: true }), "failure");
  assert.match(replaceRecordText({ failed: true }, breakdown), /^Records a failure: Pump P1's time at Pump 3 ends as a failure \(mode not known\)/);
  assert.match(replaceRecordText({ failed: true }, breakdown, "Seal leaking"), /\(Seal leaking\)/);
  // Preventive work keeps the planned replacement, and says it's a suspension.
  for (const type of ["preventive", "inspection", "other", undefined]) {
    assert.equal(defaultFailed({ ...fitted, type }), false);
  }
  assert.equal(replaceReason({ failed: false }), "planned");
  assert.match(replaceRecordText({ failed: false }, { ...fitted, type: "preventive" }), /still running \(a suspension\)/);
  assert.match(replaceRecordText({ failed: true }, { type: "corrective" }), /Nothing is fitted here/);
});

test("a serial typed with no name still goes as the new item", () => {
  assert.deepEqual(newItemBody({ kind: "replace", new_serial: "MS65-0031" }), { name: "", serial: "MS65-0031" });
  assert.deepEqual(newItemBody({ kind: "replace", new_name: "Seal", new_serial: "" }), { name: "Seal", serial: "" });
  assert.equal(newItemBody({ kind: "replace" }), null);
  assert.equal(newItemBody({ kind: "repair", new_serial: "X" }), null);
});

test("a replacement's new item left blank is named after what it replaces, or the part", () => {
  const fitted = { item: { name: "Pump set", serial: "FP-1" } };
  assert.deepEqual(newItemBody({ kind: "replace", failed: false }, fitted), { name: "Pump set", serial: "" }); // never the old one's serial
  assert.equal(newItemBody({ kind: "replace", part_id: "p1" }, fitted), null); // the server names it after the part
  assert.equal(newItemBody({ kind: "replace" }, null), null); // nothing fitted: the server asks what went in
  assert.equal(newItemBody({ kind: "repair" }, fitted), null);
});

test("an action inside the work order's position uses that position's fitted item and modes", () => {
  const wo = {
    position: { id: "pump", name: "P-202" }, fitted: { item: { name: "Pump" } }, failure_modes: [{ id: "a", text: "Bearing" }],
    suggested_parts: [{ part: { id: "p1" } }],
    inside_positions: [{ id: "seal", name: "Mechanical seal", label: "Mechanical seal", fitted: { item: { name: "Seal 17" } },
      failure_modes: [{ id: "b", text: "Leak" }], class_failure_modes: ["Worn faces"], parts_list: [{ part: { id: "p2" } }] }],
  };
  const own = closeTarget(wo, "");
  assert.equal(own.fitted.item.name, "Pump");
  assert.equal(own.failure_modes[0].text, "Bearing");
  const seal = closeTarget(wo, "seal");
  assert.equal(seal.id, "seal");
  assert.equal(seal.fitted.item.name, "Seal 17");
  assert.deepEqual(seal.failure_modes.map((m) => m.text), ["Leak"]);
  assert.equal(seal.suggested_parts[0].part.id, "p2");
  assert.match(foundFailedText(seal), /Seal 17 at Mechanical seal as failed some time between its last good check/);
});

test("followUpText: what was found and where, beside the button", () => {
  const pump = { kind: "position", id: "P", name: "Pump" };
  assert.deepEqual([
    { finding: "found_failed", subject: pump, line: null, notes: "Dripping" },
    { finding: "found_failed", subject: pump, line: "Check the seal", notes: "Dripping" },
    { finding: "problem", subject: pump, line: "Check the gauge", notes: "Cracked glass" },
    { finding: "degraded", subject: { ...pump, name: "Valve" }, line: "Work the valve", notes: "" },
    { finding: "degraded", subject: { ...pump, name: "" }, line: null, notes: "" },
  ].map(followUpText), [
    "Found failed on Pump, and nothing was fixed here.",
    "Found failed on Pump (Check the seal: Dripping), and nothing was fixed here.",
    "Problem on Pump (Check the gauge: Cracked glass), and nothing was fixed here.",
    "Found degraded on Valve (Work the valve), and nothing was fixed here.",
    "Found degraded, and nothing was fixed here.",
  ]);
});
