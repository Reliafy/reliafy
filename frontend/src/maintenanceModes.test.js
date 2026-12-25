import { test } from "node:test";
import assert from "node:assert/strict";
import { failureModeBody, failureModeNamed, failureModeReady, modeFromReports } from "./maintenanceModes.js";

test("a position's mode goes by id, any other by its words", () => {
  assert.deepEqual(failureModeBody({ choice: "id:fm1" }), { failure_mode_id: "fm1", failure_mode_text: null });
  assert.deepEqual(failureModeBody({ choice: "text:Seal leaking" }),
    { failure_mode_id: null, failure_mode_text: "Seal leaking" });
  assert.deepEqual(failureModeBody({ choice: "new", typed: "  Impeller cracked " }),
    { failure_mode_id: null, failure_mode_text: "Impeller cracked" });
  assert.deepEqual(failureModeBody({ choice: "" }), { failure_mode_id: null, failure_mode_text: null });
  assert.deepEqual(failureModeBody(null), { failure_mode_id: null, failure_mode_text: null });
});

test("typing one in needs the words", () => {
  assert.equal(failureModeReady({ choice: "new", typed: " " }), false);
  assert.equal(failureModeReady({ choice: "new", typed: "Worn" }), true);
  assert.equal(failureModeReady({ choice: "" }), true);
  assert.equal(failureModeNamed({ choice: "" }), false);
  assert.equal(failureModeNamed({ choice: "id:x" }), true);
});

test("a replacement starts from how the open failure report says it failed", () => {
  const position = { failure_modes: [{ id: "fm1", text: "Diaphragm split" }] };
  assert.equal(modeFromReports(position), null);
  assert.equal(modeFromReports({ ...position, open_failure_reports: [{ id: "r1", label: "FR-1" }] }), null);
  const report = (mode) => ({ ...position, open_failure_reports: [{ id: "r2", label: "FR-2" }, { id: "r1", label: "FR-1", failure_mode: mode }] });
  assert.deepEqual(modeFromReports(report({ id: "fm1", text: "Diaphragm split" })), { value: { choice: "id:fm1", typed: "" }, report: "FR-1" });
  // One analysed on a position above isn't in the list here: its words.
  assert.deepEqual(modeFromReports(report({ id: "up", text: "Seal leaks" })).value, { choice: "new", typed: "Seal leaks" });
});
