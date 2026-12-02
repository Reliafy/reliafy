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

test("faultsReading: the faults left first, with the range and the testing to 95%", () => {
  const r = faultsReading(GO);
  assert.equal(r.title, "Faults left");
  assert.match(r.text, /^About 3\.02 faults are left \(1 to 9\.1, 90% two-sided\), of 48 expected in all\./);
  assert.match(r.text, /45 found by 400 hours \(94% of the expected total\)\./);
  assert.match(r.text, /Testing to 433 hours \(298 to 617 hours, 90% two-sided\) would find 95% of all faults: 33 hours more\./);
  assert.doesNotMatch(r.text, /NaN|undefined/);
});

test("faultsReading: per system, reached inside the test, and Musa-Okumoto's reason", () => {
  const fleet = { ...GO, faults: { ...GO.faults, per_system: true, found: 15, to_share: { ...GO.faults.to_share, reached: true, more: 0 } } };
  const r = faultsReading(fleet);
  assert.match(r.text, /faults are left per system/);
  assert.match(r.text, /15 found per system/);
  assert.match(r.text, /inside the test\./);
  const mo = { ...GO, model: { id: "musa_okumoto" }, faults: { finite: false, reason: "No total." } };
  assert.deepEqual(faultsReading(mo), { title: "Faults left", text: "No total." });
  assert.equal(faultsReading({ model: { id: "crow_amsaa" } }), null);
});

test("software growth: no overhaul interval, the answer line names the faults left", () => {
  assert.ok(isSoftwareGrowth(GO));
  assert.ok(!isSoftwareGrowth({ family: "nhpp", model: { id: "crow_amsaa" } }));
  assert.deepEqual(planViews(GO, { modelId: "m1" }).map((p) => p.value), ["projection"]);
  assert.deepEqual(planViews({ ...GO, model: { id: "crow_amsaa" } }, { modelId: "m1" }).map((p) => p.value),
    ["projection", "overhaul", "replace"]);
  assert.match(recurrentAnswer(GO).join(" · "), /about 3\.02 faults left \(90% two-sided range 1–9\.1\)/);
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
