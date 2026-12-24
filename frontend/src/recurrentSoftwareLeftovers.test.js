import test from "node:test";
import assert from "node:assert/strict";
import {
  growthCurve, isSoftwareGrowth, planViews, predictionCheckApplies, predictionRows, predictionWords, recurrentTabs, terminationText,
} from "./recurrentResults.js";
import { recurrentFields, recurrentIssues } from "./recurrentMapping.js";

const GO = { family: "nhpp", unit: "Hours", model: { id: "goel_okumoto" }, params: [{ name: "a", value: 48 }, { name: "b", value: 0.0069 }],
  n_systems: 1, n_events: 45, mcf: { observed: { x: [1] } } };
const JM = { ...GO, model: { id: "jelinski_moranda" }, fault_count: true, params: [{ name: "N", value: 47 }, { name: "phi", value: 0.0074 }] };

test("a software growth Poisson process offers the release time; a fault-count model doesn't", () => {
  assert.deepEqual(planViews(GO, { modelId: "m1" }).map((p) => p.value), ["release", "reach", "projection"]);
  assert.ok(!planViews(JM, { modelId: "m1" }).some((p) => p.value === "release" || p.value === "overhaul"));
  assert.deepEqual(planViews(GO), []); // a preview (no saved model): no server tools
});

test("a fault-count model is software growth with no Calculator", () => {
  assert.ok(isSoftwareGrowth(JM));
  assert.equal(growthCurve(JM), null);
  assert.ok(!recurrentTabs(JM, {}).some((t) => t.id === "calc"));
  assert.ok(recurrentTabs(GO, {}).some((t) => t.id === "calc"));
});

test("the prediction check applies to one stream of failure times", () => {
  assert.ok(predictionCheckApplies(GO));
  assert.ok(predictionCheckApplies(JM));
  assert.ok(!predictionCheckApplies({ ...GO, n_systems: 3 }));
  assert.ok(!predictionCheckApplies({ ...GO, data_layout: "panel" }));
  assert.ok(!predictionCheckApplies({ ...GO, n_events: 8 }));
  assert.equal(predictionRows(null), null);
  const rows = predictionRows({ steps: 35, rows: [
    { id: "goel_okumoto", name: "Goel-Okumoto", predicted: 28, delta: 0, u_distance: 0.12, u_critical: 0.25, u_beyond: false, u_side: "later",
      y_distance: 0.1, y_critical: 0.25, y_beyond: false },
  ] });
  assert.deepEqual(rows[0].u, { d: 0.12, crit: 0.25, beyond: false, side: "later" });
  assert.equal(rows[0].steps, 35);
});

test("the prediction check names a model only where models were scored", () => {
  const row = (name, predicted, delta, scored) => ({ id: name, name, predicted, delta, scored });
  const blank = { start: 10, failures: 85, steps: 75, common: 0, rows: [row("Goel-Okumoto", 26, null), row("Littlewood-Verrall", 0, null)] };
  assert.ok(!predictionWords(blank).finding.includes("Goel-Okumoto")); // a result kept before: every score blank
  const p = { ...blank, common: 26, rows: [row("Inflection S-shaped", 47, 0, true), row("Crow-AMSAA", 75, 4.5, true), row("Littlewood-Verrall", 0, null, false)] };
  assert.equal(predictionWords(p).finding, "Highest prequential likelihood: Inflection S-shaped");
  assert.match(predictionWords(p).steps, /over the 26 steps the models scored all predicted\. Not scored, too few predictions: Littlewood-Verrall\./);
  assert.equal(predictionRows(p)[2].scored, false);
  assert.equal(predictionWords(null), null);
});

test("counts at inspections: sent as panel, need n, take no status or record end", () => {
  const map = { i: "pump", x: "hours", n: "found", panel: true };
  assert.deepEqual(recurrentFields(map), [["i", "pump"], ["x", "hours"], ["panel", "true"], ["n", "found"]]);
  assert.deepEqual(recurrentIssues(map), []);
  assert.equal(recurrentIssues({ ...map, n: "" })[0].row, "n");
  assert.equal(recurrentIssues({ ...map, c: "status" })[0].row, "c");
  const r = { n_systems: 12, unit: "Hours", end_of_observation: 1328.5, termination: { kind: "time", end: 1328.5, source: "inspections" } };
  assert.equal(terminationText(r), "counts at inspections: each system to its last inspection (the latest 1,328.5 hours)");
});
