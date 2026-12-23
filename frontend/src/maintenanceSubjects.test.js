// Run with: node --test src/
// What a task or work order is on: a position, an item or a location.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  actionKinds, closeActionBlocker, closeActionKind, closeTarget, defaultCloseKind, defaultFailed, followUpText, followUps, foundFailedText, itemAtText, newItemBody, replaceReason, replaceRecordText, subjectApiPath, subjectBadge, subjectPath, taskUnits, whileStoredText,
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

test("followUps: a found-failed check with nothing fixed offers a corrective work order there", () => {
  const wo = {
    number: 12, status: "closed", closed: "2026-11-09", position: { id: "P", name: "Pump 3" },
    actions: [
      { kind: "inspect", finding: "found_failed", position: { id: "S", name: "Seal" }, failure_mode: { text: "Seal leaks" } },
      { kind: "inspect", finding: "ok" },
    ],
  };
  const out = followUps(wo);
  assert.equal(out.length, 1);
  assert.equal(out[0].body.position_id, "S");
  assert.equal(out[0].body.type, "corrective");
  assert.equal(out[0].body.title, "Fix Seal: Seal leaks");
  assert.match(out[0].body.notes, /#12/);
  // Replaced on the same order: nothing to follow up.
  assert.deepEqual(followUps({ ...wo, actions: [...wo.actions, { kind: "replace", position: { id: "S" } }] }), []);
  // Open orders and OK findings: none.
  assert.deepEqual(followUps({ ...wo, status: "open" }), []);
  assert.deepEqual(followUps({ ...wo, actions: [{ kind: "inspect", finding: "ok" }] }), []);
});

test("followUps: each problem on a package's lines offers a repair job of its own", () => {
  const pump = { kind: "position", id: "P", name: "Pump" }, valve = { kind: "position", id: "V", name: "Valve" };
  const yard = { kind: "location", id: "L", name: "Yard" };
  const lines = [
    { task_id: "a", name: "Check the seal", position_id: "P", subject: pump, state: "problem",
      finding: { kind: "inspect", finding: "found_failed", failure_mode_id: "m", notes: "Dripping" } },
    { task_id: "b", name: "Check the gauge", position_id: "P", subject: pump, state: "problem", finding: { kind: "other", notes: "Cracked glass" } },
    { task_id: "c", name: "Work the valve", position_id: "V", subject: valve, state: "problem", finding: { kind: "inspect", finding: "degraded", notes: "" } },
    { task_id: "d", name: "Walk the yard", position_id: null, subject: yard, state: "problem", finding: { kind: "other", notes: "Gate off its hinge" } },
    { task_id: "e", name: "Grease it", position_id: "P", subject: pump, state: "done" },
    { task_id: "f", name: "Patch it", position_id: "V", subject: valve, state: "problem", finding: { kind: "repair", notes: "Patched" } },
  ];
  // What closing records for them: the same findings, as actions at each line's position.
  const actions = [
    { kind: "inspect", finding: "found_failed", position: { id: "P", name: "Pump" }, failure_mode: { id: "m", text: "Seal leaks" }, notes: "Dripping" },
    { kind: "other", finding: null, position: { id: "P", name: "Pump" }, notes: "Cracked glass" },
    { kind: "inspect", finding: "degraded", position: { id: "V", name: "Valve" }, notes: "" },
    { kind: "other", finding: null, position: null, notes: "Gate off its hinge" },
    { kind: "repair", finding: null, position: { id: "V", name: "Valve" }, notes: "Patched" },
  ];
  const wo = { number: 7, status: "closed", closed: "2026-11-21", package: { id: "W" }, lines, actions };
  const out = followUps(wo);
  assert.deepEqual(out.map((f) => f.body), [
    { position_id: "P", type: "corrective", title: "Fix Pump: Seal leaks", notes: "Raised from work order #7, closed 2026-11-21: found failed on “Check the seal”. Dripping" },
    { position_id: "P", type: "corrective", title: "Fix Pump: Cracked glass", notes: "Raised from work order #7, closed 2026-11-21: a problem on “Check the gauge”. Cracked glass" },
    { position_id: "V", type: "corrective", title: "Fix Valve: Work the valve", notes: "Raised from work order #7, closed 2026-11-21: found degraded on “Work the valve”." },
    { location_id: "L", type: "corrective", title: "Fix Yard: Gate off its hinge", notes: "Raised from work order #7, closed 2026-11-21: a problem on “Walk the yard”. Gate off its hinge" },
  ]);
  assert.equal(new Set(out.map((f) => f.key)).size, 4);
  assert.deepEqual(out.map(followUpText), [
    "Found failed on Pump (Check the seal: Dripping), and nothing was fixed here.",
    "Problem on Pump (Check the gauge: Cracked glass), and nothing was fixed here.",
    "Found degraded on Valve (Work the valve), and nothing was fixed here.",
    "Problem on Yard (Walk the yard: Gate off its hinge), and nothing was fixed here.",
  ]);
  // The pump repaired at the close, as an action of its own: nothing left to do there.
  assert.deepEqual(followUps({ ...wo, actions: [...actions, { kind: "repair", position: { id: "P" } }] }).map((f) => f.position.id), ["V", "L"]);
  // An inspection given at the close still offers its own, once a position.
  const more = { kind: "inspect", finding: "found_failed", position: { id: "Q", name: "Fan" }, notes: "Seized" };
  assert.deepEqual(followUps({ ...wo, actions: [...actions, more, more] }).map((f) => f.key).slice(4), ["Q"]);
  // A visit with every line done: none.
  assert.deepEqual(followUps({ ...wo, lines: [lines[4]], actions: [] }), []);
});
