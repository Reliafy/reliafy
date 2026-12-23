import { test } from "node:test";
import assert from "node:assert/strict";
import { copiedNote, needsOf, needsRows, needsSummary, safetyOf, togetherRows, whyRows } from "./jobNeeds.js";

const SEAL = {
  task_id: "seal", name: "Check the seal", copied: true, permits: ["Confined space"], isolation: "Lock out MCC-3",
  access_equipment: "Scaffold", downtime_hours: 3, duration_hours: 1.5, trade: "Mechanic",
  labour: [{ people: 2, hours: 1.5 }], tools: [{ name: "Torque wrench", qty: 1, note: "0-200 Nm" }],
  spares: [{ name: "O-ring", part_number: "OR-40", qty: 2 }], consumables: [{ name: "Grease", qty: 0.2, unit: "kg" }],
  method: "Maker's manual, section 7",
  why: { source: "statutory", reference: "AS 3788 s4", outcome: null,
    failure_modes: [{ id: "m", text: "Seal leaks", consequence: "safety", consequence_text: "Hidden · Safety" }, { id: "n", text: "Seal binds" }] },
};
const WELD = { task_id: "weld", name: "Weld the bracket", copied: true, permits: ["Hot work", "confined space"], why: { source: "manual" } };
const WIPE = { task_id: "wipe", name: "Wipe it down", copied: true, why: { source: "rcm" } };
const visit = (tasks, more = {}) => ({
  package: { id: "p" }, needs: { copied: true, tasks, ...more },
  lines: tasks.map((t) => ({ task_id: t.task_id, name: t.name, subject: { id: "x", name: t.task_id === "seal" ? "Pump 1" : "Valve 2" } })),
});

test("one task's permits and isolation come first, each on its own row", () => {
  assert.deepEqual(safetyOf({ needs: { copied: true, tasks: [SEAL] } }), {
    rows: [{ label: "Permit", text: "Confined space", on: "" }, { label: "Isolation", text: "Lock out MCC-3", on: "" }], changed: [],
  });
  // Nothing recorded, or a work order raised from no task: nothing to say.
  assert.equal(safetyOf({ needs: { copied: true, tasks: [WIPE] } }), null);
  assert.equal(safetyOf({ needs: null }), null);
});

test("a package's job says which lines each permit is for, once each", () => {
  const { rows } = safetyOf(visit([SEAL, WELD, WIPE]));
  assert.deepEqual(rows, [
    { label: "Permit", text: "Confined space", on: "Check the seal, Pump 1; Weld the bracket, Valve 2" },
    { label: "Permit", text: "Hot work", on: "Weld the bracket, Valve 2" },
    { label: "Isolation", text: "Lock out MCC-3", on: "Check the seal, Pump 1" },
  ]);
  const lots = Array.from({ length: 5 }, (_, i) => ({ ...WELD, task_id: `w${i}`, name: `Weld ${i}` }));
  assert.equal(safetyOf(visit(lots)).rows[0].on, "every line");
  assert.equal(safetyOf(visit([...lots, WIPE])).rows[0].on, "5 of 6 lines");
});

test("permits changed on the task since the job was raised are said beside the copy", () => {
  const { rows, changed } = safetyOf({ needs: { copied: true, tasks: [{ ...SEAL, task_now: { permits: ["Hot work"], isolation: "" } }] } });
  assert.equal(rows[0].text, "Confined space");
  assert.deepEqual(changed, [{ name: "", text: "permits are now Hot work; isolation is now none" }]);
  // A permit added to a task that had none.
  assert.deepEqual(safetyOf({ needs: { copied: true, tasks: [{ ...WIPE, task_now: { permits: [], isolation: "Lock out" } }] } }),
    { rows: [], changed: [{ name: "", text: "isolation is now Lock out" }] });
  // On a package's job, which line it is.
  assert.deepEqual(safetyOf(visit([SEAL, { ...WELD, task_now: { permits: [], isolation: "" } }])).changed,
    [{ name: "Weld the bracket, Valve 2", text: "permits are now none" }]);
});

test("the rest of what a task needs, as rows; only what's set", () => {
  assert.deepEqual(needsRows(SEAL).map((r) => `${r.label}: ${r.text}`), [
    "Labour: 2 × Mechanic for 1.5 h", "Takes: 1.5 h", "Downtime: 3 h", "Access equipment: Scaffold",
    "Tools: 1 × Torque wrench (0-200 Nm)", "Parts: 2 × OR-40 O-ring", "Consumables: 0.2 kg Grease", "Method: Maker's manual, section 7",
  ]);
  assert.deepEqual(needsRows(SEAL, { safety: true }).slice(0, 2).map((r) => r.label), ["Permits", "Isolation"]);
  assert.deepEqual(needsRows(WIPE, { safety: true }), []);
  assert.deepEqual(needsRows(null), []);
  assert.equal(needsSummary(needsRows(SEAL, { safety: true })), "2 × Mechanic for 1.5 h · 2 × OR-40 O-ring");
});

test("why the task exists: its source with the reference, and what it prevents", () => {
  assert.deepEqual(whyRows(SEAL.why), [
    { label: "Source", text: "Law, regulation or standard: AS 3788 s4" },
    { label: "Prevents", text: "Seal leaks (hidden · safety), Seal binds" },
  ]);
  assert.deepEqual(whyRows(WIPE.why), [{ label: "Source", text: "RCM decision" }]);
  assert.deepEqual(whyRows(null), []);
});

test("a job from before the copy says it shows its task as it is now", () => {
  assert.equal(copiedNote({ copied: true, tasks: [SEAL] }), "");
  assert.equal(copiedNote(null), "");
  assert.match(copiedNote({ copied: false, tasks: [{ ...SEAL, copied: false }] }), /what its task says now/);
  assert.match(copiedNote({ copied: false, tasks: [{ ...SEAL, copied: false }, { ...WELD, copied: false }] }), /what its tasks say now/);
  assert.match(copiedNote({ copied: false, tasks: [SEAL, { ...WELD, copied: false }] }), /^Some lines/);
});

test("a line finds its own needs, and a visit's are added up without the permits said first", () => {
  const wo = visit([SEAL, WELD]);
  assert.equal(needsOf(wo, "weld").name, "Weld the bracket");
  assert.equal(needsOf(wo, "none"), null);
  assert.equal(needsOf({ needs: null }, "weld"), null);
  const together = { labour_hours: 2, labour: [{ trade: "Mechanic", hours: 2 }], tools: [], spares: [], consumables: [], permits: ["Hot work"] };
  assert.deepEqual(togetherRows({ together }).map((r) => r.label), ["Labour"]);
  assert.deepEqual(togetherRows({ together }, { safety: true }).map((r) => r.label), ["Labour", "Permits"]);
});
