import { test } from "node:test";
import assert from "node:assert/strict";
import { calcCurveCsvRows, causesCsvRows, duaneCsvRows, mcfCsvRows, nextFailureCsvRows } from "./recurrentCsv.js";

const R = {
  unit: "hours",
  ci_level: 0.9,
  family: "nhpp",
  model: { id: "crow_amsaa", name: "Crow-AMSAA (NHPP)" },
  mcf: {
    observed: { x: [100, 250], mcf: [0.5, 1.25], lower: [0.2, 0.8], upper: [1.1, 1.9] },
    fitted: { x: [0, 125, 250], mcf: [0, 0.6, 1.3] },
  },
};

test("the MCF CSV holds the observed steps with their 90% band, then the fitted curve", () => {
  const rows = mcfCsvRows(R);
  assert.deepEqual(rows[0], ["Series", "Time (hours)", "Cumulative failures per system (MCF)",
    "90% two-sided, lower", "90% two-sided, upper"]);
  assert.deepEqual(rows[1], ["Failures so far (observed)", 100, 0.5, 0.2, 1.1]);
  assert.deepEqual(rows[2], ["Failures so far (observed)", 250, 1.25, 0.8, 1.9]);
  assert.deepEqual(rows[4], ["Fitted: Crow-AMSAA (NHPP)", 125, 0.6, "", ""]);
  assert.equal(rows.length, 1 + 2 + 3);
});

test("a simulated fitted curve says so, and a covariate model gives one curve per level", () => {
  const sim = mcfCsvRows({ ...R, mcf: { ...R.mcf, fitted: { x: [1], mcf: [0.1], simulated: true } } });
  assert.equal(sim.at(-1)[0], "Fitted: Crow-AMSAA (NHPP) (simulated)");
  const reg = mcfCsvRows({ ...R, family: "regression", mcf: { ...R.mcf, groups: [
    { label: "Site A", x: [1, 2], mcf: [0.1, 0.2] }, { label: "Site B", x: [1], mcf: [0.3] }] } });
  assert.deepEqual(reg.slice(3).map((r) => r[0]), ["Fitted: Site A", "Fitted: Site A", "Fitted: Site B"]);
});

test("the by-cause CSV names each cause's rows", () => {
  const rows = causesCsvRows({ unit: "", ci_level: 0.9, by_cause: { causes: [
    { label: "Seal", mcf: { x: [5], mcf: [0.25], lower: [0.1], upper: [0.6] } },
    { label: "Bearing", mcf: { x: [7], mcf: [0.5], lower: null, upper: null } }] } });
  assert.equal(rows[0][1], "Time");
  assert.deepEqual(rows.slice(1), [["Seal", 5, 0.25, 0.1, 0.6], ["Bearing", 7, 0.5, "", ""]]);
});

test("the Calculator's curve CSV names the function and its unit", () => {
  assert.deepEqual(calcCurveCsvRows({ x: [0, 10], y: [null, 0.02], fn: "rocof", unit: "hours" }),
    [["Time (hours)", "Failure rate (ROCOF) (failures per hour)"], [0, ""], [10, 0.02]]);
  assert.equal(calcCurveCsvRows({ x: [], y: [], fn: "mtbf", unit: "days" })[0][1], "Mean time between failures (days)");
  assert.equal(calcCurveCsvRows({ x: [], y: [], fn: "N", unit: "" })[0][1], "Expected failures per system N(t)");
});

test("the next-failure CSV gives each system's curve", () => {
  const rows = nextFailureCsvRows({ unit: "hours", next_failure: { x: [0, 50], curves: [{ system: "P1", sf: [1, 0.8] }] } });
  assert.deepEqual(rows, [["System", "Time from now (hours)", "Chance of no failure yet (0 to 1)"],
    ["P1", 0, 1], ["P1", 50, 0.8]]);
});

test("the Duane CSV gives the cumulative MTBF, time over failures per system", () => {
  const rows = duaneCsvRows(R);
  // 100 / 0.5 = 200; 250 / 1.25 = 200; the fitted curve from the first failure on.
  assert.deepEqual(rows.slice(1, 3), [["The data", 100, 200], ["The data", 250, 200]]);
  assert.deepEqual(rows.slice(3).map((r) => r[1]), [125, 250]);
  assert.ok(Math.abs(rows[3][2] - 125 / 0.6) < 1e-12);
});
