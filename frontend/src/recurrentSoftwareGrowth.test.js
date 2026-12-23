import test from "node:test";
import assert from "node:assert/strict";
import {
  faultsReading, growthCurve, isSoftwareGrowth, paramLabel, planViews, recurrentAnswer, scaledParam,
} from "./recurrentResults.js";

// The firmware test: Goel-Okumoto fitted to 45 defects in 400 hours.
const GO = {
  family: "nhpp", unit: "Hours", ci_level: 0.9, model: { id: "goel_okumoto", name: "Goel-Okumoto (NHPP)" },
  params: [{ name: "a", value: 48.0169, ci: [37.23, 61.92] }, { name: "b", value: 0.0069178, ci: [0.0048, 0.00996] }],
  rocof: 0.0208743, mtbf: 47.906, n_systems: 1, n_events: 45,
  faults: {
    model: "goel_okumoto", finite: true, at: 400, found: 45, per_system: false, share: 0.95, level: 0.9,
    total: 48.0169, total_ci: [37.23, 61.92], remaining: 3.0175, remaining_ci: [1.0001, 9.104],
    expected_found: 44.9994, share_found: 0.93716,
    to_share: { share: 0.95, at: 433.04, ci: [297.5, 617.1], more: 33.04, reached: false },
  },
};

test("software growth: parameters by meaning, the rate per 1,000 hours", () => {
  assert.equal(paramLabel(GO, "a"), "Faults expected in all a");
  const b = scaledParam(GO, GO.params[1]);
  assert.equal(b.label, "Rate each fault is found b (per 1,000 hours)");
  assert.ok(Math.abs(b.value - 6.9178) < 1e-9);
  const mo = { family: "nhpp", unit: "Hours", model: { id: "musa_okumoto" } };
  assert.equal(paramLabel(mo, "theta"), "Drop in the rate per failure θ");
});

test("faultsReading: numbers only; a reason only when the model has no total (#1393)", () => {
  assert.equal(faultsReading(GO), null); // a finite total shows as labelled figures, not a sentence
  const mo = { ...GO, model: { id: "musa_okumoto" }, faults: { finite: false, reason: "No total." } };
  assert.deepEqual(faultsReading(mo), { title: "Faults left", text: "No total." });
  assert.deepEqual(faultsReading({ ...mo, faults: { finite: false } }), { title: "Faults left", text: "This model has no total number of faults." });
  assert.equal(faultsReading({ model: { id: "crow_amsaa" } }), null);
});

test("software growth: the release time, no overhaul interval, the answer line names the faults left", () => {
  assert.ok(isSoftwareGrowth(GO));
  assert.ok(!isSoftwareGrowth({ family: "nhpp", model: { id: "crow_amsaa" } }));
  assert.deepEqual(planViews(GO, { modelId: "m1" }).map((p) => p.value), ["release", "reach", "projection"]);
  assert.deepEqual(planViews({ ...GO, model: { id: "crow_amsaa" } }, { modelId: "m1" }).map((p) => p.value),
    ["reach", "projection", "overhaul", "replace"]);
  assert.match(recurrentAnswer(GO).join(" · "), /about 3\.02 faults left \(1 to 9\.1, 90% two-sided\)/);
});

test("growthCurve: the closed forms, past the end of the test", () => {
  const go = growthCurve(GO);
  const { a, b } = { a: 48.0169, b: 0.0069178 };
  assert.ok(Math.abs(go.mcf(600) - 47.26) < 0.01);
  assert.ok(Math.abs(go.mcf(600) - go.mcf(400) - 2.261) < 1e-3);
  assert.ok(Math.abs(go.rocof(400) - a * b * Math.exp(-b * 400)) < 1e-12);
  const ys = growthCurve({ ...GO, model: { id: "yamada_delayed_s" }, params: [{ name: "a", value: 10 }, { name: "b", value: 0.1 }] });
  assert.ok(Math.abs(ys.mcf(10) - 10 * (1 - 2 * Math.exp(-1))) < 1e-12);
  const inf = growthCurve({ ...GO, model: { id: "inflection_s" }, params: [{ name: "a", value: 10 }, { name: "b", value: 0.1 }, { name: "psi", value: 0 }] });
  assert.ok(Math.abs(inf.mcf(10) - 10 * (1 - Math.exp(-1))) < 1e-12);
  const mo = growthCurve({ ...GO, model: { id: "musa_okumoto" }, params: [{ name: "lambda0", value: 2 }, { name: "theta", value: 0.5 }] });
  assert.ok(Math.abs(mo.mcf(3) - Math.log(4) / 0.5) < 1e-12 && Math.abs(mo.rocof(3) - 0.5) < 1e-12);
  assert.equal(growthCurve({ family: "nhpp", model: { id: "crow_amsaa" } }), null);
});
