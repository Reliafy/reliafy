import test from "node:test";
import assert from "node:assert/strict";
import { calculationReplaces, evidenceGone, goesSaid, goneLines, goneSaid, notesWith } from "./evidenceGone.js";
import { decisionWithKind, decisionWithNewFirst, decisionWithOutcome } from "./rcmWorksheet.js";

const model = { type: "model", id: "m1" };
const rtf = { outcome: "rtf", rtf_basis: "random", evidence: model, artifact_name: "Seal life" };
const when = new Date(2026, 11, 24);

test("a decision changed: the model it rested on is named in the notes, and said", () => {
  const next = decisionWithNewFirst(rtf, { outcome: "on_condition", task: "Leak check", interval: 2, interval_unit: "weeks" });
  assert.equal(next.evidence, undefined); // a life model for run to failure isn't an on-condition check's evidence
  const gone = evidenceGone(rtf, next);
  assert.deepEqual(goneLines(gone, when), ["Evidence until 24 Dec 2026 (run to failure): “Seal life”, a life model."]);
  assert.equal(notesWith("Seen twice.", goneLines(gone, when)), "Seen twice.\n\nEvidence until 24 Dec 2026 (run to failure): “Seal life”, a life model.");
  assert.equal(goneSaid(gone), " “Seal life” is no longer its evidence: named in the notes.");
  assert.equal(evidenceGone(rtf, null).length, 1); // the decision cleared
});

test("what stays linked is never said to have gone", () => {
  const report = { ...rtf, evidence: { type: "report", id: "r1" }, artifact_name: "Seal study" };
  assert.deepEqual(evidenceGone(report, decisionWithOutcome(report, [], "accept")), []);
  assert.deepEqual(evidenceGone(rtf, { ...rtf }), []);
  assert.deepEqual(evidenceGone({ outcome: "rtf" }, null), []);
  assert.deepEqual(evidenceGone(null, { outcome: "accept" }), []);
  assert.equal(goneSaid([]), "");
});

test("a combination: only the member whose kind changes loses its own", () => {
  const d = { outcome: "fixed_interval", outcomes: [
    { outcome: "fixed_interval", task_id: "a", interval: 1, evidence: { type: "strategy_analysis", id: "s1" }, artifact_name: "Seal: replacement interval" },
    { outcome: "on_condition", task_id: "b", interval: 2, evidence: { type: "strategy_analysis", id: "s2" }, artifact_name: "Seal: check interval" }] };
  const gone = evidenceGone(d, decisionWithKind(d, [], "a", "on_condition"));
  assert.deepEqual(gone, [{ name: "Seal: replacement interval", kind: "an analysis", was: "replace at age" }]);
});

test("using a calculation says which analysis it replaces, not an earlier run of itself, and leaves a model linked", () => {
  const d = { outcome: "fixed_interval", task_id: "a", evidence: { type: "strategy_analysis", id: "s1" }, artifact_name: "Seal: cost comparison" };
  assert.equal(goesSaid(calculationReplaces(d, "a", "Seal: replacement interval")),
    "Using it replaces “Seal: cost comparison” as the evidence; the notes keep its name.");
  assert.deepEqual(calculationReplaces({ ...d, artifact_name: "Seal: replacement interval" }, "a", "Seal: replacement interval"), []);
  assert.deepEqual(calculationReplaces({ ...d, evidence: model }, "a", "x"), []);
  assert.deepEqual(calculationReplaces(null, "a", "x"), []);
});
