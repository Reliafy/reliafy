import { test } from "node:test";
import assert from "node:assert/strict";
import { blockLine, hoursPerUnit, lifeLine, modelMean, rateText, repairLine, unitAbbr } from "./components/rbdModelText.js";

const exp = (r) => ({ distribution: "Exponential", distribution_id: "exponential", params: [{ name: "failure_rate", value: r }] });
const wb = (a, b) => ({ distribution: "Weibull", distribution_id: "weibull", params: [{ name: "alpha", value: a }, { name: "beta", value: b }] });
const ln = (mu, s) => ({ distribution: "Lognormal", distribution_id: "lognormal", params: [{ name: "mu", value: mu }, { name: "sigma", value: s }] });

test("a block's one line", () => {
  assert.equal(blockLine({ model: exp(5e-7), repair: exp(1 / 8) }, "Hours", true), "MTBF 2,000,000\u00a0h · MTTR 8 h");
  assert.equal(lifeLine(wb(4000, 2), "Hours"), "Weibull · η 4,000 h · β 2");
  assert.equal(lifeLine(wb(4000, 2), "Hours", { short: true }), "η 4,000 h · β 2");
  assert.equal(lifeLine(exp(1e-3), "Cycles", { short: true }), "MTTF 1,000\u00a0cycles");
  assert.equal(blockLine({ model: wb(4000, 2), instant_repair: true }, "Hours", true), "Weibull · η 4,000 h · β 2 · instant repair");
  assert.equal(blockLine({ model: exp(1e-3) }, "Cycles", false), "MTTF 1,000\u00a0cycles");
});

test("a constant rate reads as its mean, and says when the unit isn't set", () => {
  assert.equal(lifeLine(exp(1e-5), "Hours"), "MTTF 100,000\u00a0h");
  assert.equal(lifeLine(exp(1e-5), "Hours", { repairable: true }), "MTBF 100,000\u00a0h");
  assert.equal(lifeLine(exp(1e-5), ""), "MTTF 100,000 · unit not set");
  assert.equal(lifeLine(exp(3e-5), "Hours"), "MTTF 33,300\u00a0h");
  assert.equal(lifeLine(exp(0), "Hours"), "λ 0/h");
});

test("means", () => {
  assert.ok(Math.abs(modelMean(wb(1000, 1)) - 1000) < 1e-6);
  assert.ok(Math.abs(modelMean(wb(1, 2)) - Math.sqrt(Math.PI) / 2) < 1e-9);
  assert.equal(repairLine(ln(Math.log(12), 0.5), "Hours"), "MTTR 13.6 h");
});

test("units", () => {
  assert.equal(unitAbbr("Hours"), "h");
  assert.equal(hoursPerUnit("Days"), 24);
  assert.equal(hoursPerUnit("Cycles"), null);
});

test("a degrading block's line says its stages", () => {
  const model = { kind: "degrading", stages: [{ capacity: 100, model: {} }, { capacity: 50, model: {} }] };
  assert.equal(lifeLine(model, "Hours"), "Degrading · 2 stages: 100 → 50");
});

test("a block linked to a saved model names it as it's called now", async () => {
  const { linkedModelName } = await import("./components/rbdModelText.js");
  const linked = { source: "saved", modelId: "m1", name: "Seal life (old name)", distribution: "Weibull" };
  assert.equal(linkedModelName(linked, { m1: "Seal life" }), "Seal life");
  assert.equal(linkedModelName(linked, {}), "Seal life (old name)"); // not readable now: the name it was linked with
  assert.equal(linkedModelName({ distribution: "Weibull", params: [] }, { m1: "x" }), null); // typed on the block
  assert.equal(linkedModelName(null), null);
});

test("the block dialog and the canvas use one name for the mean life", async () => {
  const { lifeLine, meanLifeName } = await import("./components/rbdModelText.js");
  const exp = { distribution: "Exponential", distribution_id: "exponential", params: [{ name: "failure_rate", value: 1 / 40000 }] };
  assert.equal(meanLifeName(false), "MTTF");
  assert.equal(meanLifeName(true), "MTBF");
  assert.match(lifeLine(exp, "Hours"), /^MTTF /);
  assert.match(lifeLine(exp, "Hours", { repairable: true }), /^MTBF /);
  const { readFileSync } = await import("node:fs");
  for (const f of ["LifeModelModal.jsx", "StandbyModal.jsx", "StandbySettings.jsx"]) {
    const src = readFileSync(new URL(`./components/${f}`, import.meta.url), "utf8");
    assert.doesNotMatch(src, /"Mean life, MTBF"/, f);
    assert.match(src, /Mean life, \$\{meanLifeName\(/, f);
  }
});

test("a standby unit that is a whole saved diagram is named as a sub-system", () => {
  assert.equal(lifeLine({ kind: "subsystem", rbd: { id: "a", name: "Pump set A" } }, "hours"), "Sub-system · Pump set A");
});

test("a safety function's constant rate reads as λ per hour, whatever unit of time it's in", () => {
  const exp = (value) => ({ distribution: "Exponential", distribution_id: "exponential", params: [{ name: "failure_rate", value }] });
  const line = (v, u) => lifeLine(exp(v), u, { repairable: true, rate: true }).replaceAll("\u00a0", " ");
  assert.equal(line(3e-6, "Hours"), "λ 3e-6 /h");
  assert.equal(line(3e-6 * 8760, "Years"), "λ 3e-6 /h");
  assert.equal(line(2.5e-4, "Demands"), "λ 2.5e-4 /demand");
  assert.match(line(3e-6, ""), /^MTBF .*unit not set$/); // nothing to write the rate per
  assert.equal(rateText(exp(3e-6), ""), null);
  assert.match(lifeLine({ distribution: "Weibull", distribution_id: "weibull", params: [{ name: "alpha", value: 1000 }, { name: "beta", value: 2 }] }, "Hours", { rate: true }), /^Weibull/);
});
