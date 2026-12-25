import { test } from "node:test";
import assert from "node:assert/strict";
import { chanceText, needsNoTime, demandsHow, oneShotEcho, oneShotLine, oneShotModel, otherChance, parseChance, parseCount, sameAtAnyTime, savedOneShot } from "./oneShot.js";

test("a chance is read as a percentage above 1, a fraction at or below", () => {
  assert.equal(parseChance("99.95"), 0.9995);
  assert.equal(parseChance("99.95%"), 0.9995);
  assert.equal(parseChance("0.9995"), 0.9995);
  assert.equal(parseChance("100"), 1);
  assert.equal(parseChance("0"), null);
  assert.equal(parseChance("101"), null);
  assert.equal(parseChance("abc"), null);
});

test("demand counts are whole numbers", () => {
  assert.equal(parseCount("42"), 42);
  assert.equal(parseCount("1,000"), 1000);
  assert.equal(parseCount("2.5"), null);
  assert.equal(parseCount("-1"), null);
});

test("the model for each way it is called on", () => {
  assert.deepEqual(oneShotModel({ chance: "99.9", how: "once" }), { kind: "per_demand", source: "params", reliability: 0.999 });
  assert.deepEqual(oneShotModel({ chance: "99.95", how: "rate", rate: "40", rateUnit: "Days" }),
    { kind: "per_demand", source: "params", reliability: 0.9995, demand_rate: 40, demand_rate_unit: "Days" });
  assert.equal(oneShotModel({ chance: "99.98", how: "count", count: "" }), null);
  const saved = { modelId: "m1", name: "Squib lot", reliability: 0.995, bound: { reliability_lower: 0.9867, confidence: 0.9 } };
  assert.deepEqual(oneShotModel({ saved, how: "once" }),
    { kind: "per_demand", source: "saved", modelId: "m1", name: "Squib lot", reliability: 0.995, bound: saved.bound });
});

test("words for the canvas and the echo", () => {
  assert.equal(chanceText(0.9995), "99.95%");
  assert.equal(oneShotLine({ kind: "per_demand", reliability: 0.9995, demand_rate: 40, demand_rate_unit: "Days" }),
    "One-shot · 99.95% · 40 per day");
  assert.equal(oneShotLine({ kind: "per_demand", reliability: 0.9998, demands: 42 }), "One-shot · 99.98% · 42 demands");
  assert.equal(oneShotLine({ kind: "per_demand", reliability: 0.98 }), "Works 98%");
  assert.equal(demandsHow({ demands: 1 }), "once");
  // ANA-OSD-01's week: 280 demands at 99.95%.
  assert.equal(oneShotEcho({ reliability: 0.9995, demands: 280 }),
    "Works on all 280 demands: 86.93% (at least one miss 13.07%, 0.14 expected).");
  assert.equal(oneShotEcho({ reliability: 0.999 }), "Works when called on: 99.9%; fails 0.1% of the time.");
});

test("a saved per-demand fit keeps its one-sided bound", () => {
  const doc = { id: "m1", name: "Squib lot", results: { per_demand: { reliability: 0.995, reliability_lower: 0.98675, confidence: 0.9, demands: 400, failures: 2 } } };
  assert.deepEqual(savedOneShot(doc), { modelId: "m1", name: "Squib lot", reliability: 0.995,
    bound: { reliability_lower: 0.98675, confidence: 0.9, demands: 400, failures: 2 } });
});

test("a rate's echo says the demands once", () => {
  assert.equal(oneShotEcho({ reliability: 0.9995, demand_rate: 40, demand_rate_unit: "Days" }),
    "In one day (40 demands), works on all of them: 98.02% (at least one miss 1.981%, 0.02 expected).");
});

test("once per landing: the model, its line and its echo", () => {
  const m = oneShotModel({ chance: "98", how: "per", per: "Starts" });
  assert.deepEqual(m, { kind: "per_demand", source: "params", reliability: 0.98, demands_per: "Starts" });
  assert.equal(demandsHow(m), "per");
  assert.equal(oneShotLine(m), "One-shot · 98% · once per start");
  assert.match(oneShotEcho(m), /each phase's starts are its demands/);
  assert.equal(oneShotModel({ chance: "98", how: "per", per: "" }), null);
});

test("a diagram of one-shot blocks gives the same figures at any time; one with a life or a demand rate doesn't", () => {
  const shot = (id, more = {}) => ({ id, type: "component", data: { model: { kind: "per_demand", reliability: 0.95, demands: 1, ...more } } });
  const ends = [{ id: "input", type: "input" }, { id: "output", type: "output" }];
  assert.equal(sameAtAnyTime([...ends, shot("a"), { id: "k", type: "knode", data: {} }, { id: "a2", type: "component", data: { repeat_of: "a" } }]), true);
  assert.equal(sameAtAnyTime([...ends, shot("a"), shot("b", { demand_rate: 2 })]), false);
  assert.equal(sameAtAnyTime([...ends, shot("a"), { id: "b", type: "component", data: { model: { distribution_id: "weibull" } } }]), false);
  assert.equal(sameAtAnyTime(ends), false);
  // A block still to be filled in, or a sub-system with no diagram chosen, says nothing about time.
  assert.equal(sameAtAnyTime([...ends, shot("a"), { id: "s", type: "subsystem", data: { label: "Sub-system" } }]), true);
  assert.equal(sameAtAnyTime([...ends, shot("a"), { id: "s", type: "subsystem", data: { rbd: { id: "r1" } } }]), false);
});

test("a target needs its mission time as soon as one block has no life yet", () => {
  const shot = { id: "a", type: "component", data: { model: { kind: "per_demand", reliability: 0.98, demands: 1 } } };
  const ends = [{ id: "input", type: "input" }, { id: "output", type: "output" }, { id: "k", type: "knode", data: {} }];
  assert.equal(needsNoTime([...ends, shot, { id: "a2", type: "component", data: { repeat_of: "a" } }]), true);
  // As the builder adds them: a load-sharing block keeps its number of units in ``units``.
  for (const blank of [{ type: "component", data: { label: "B" } }, { type: "subsystem", data: { rbd: null } },
    { type: "standby", data: { model: null, spares: 1, cold: true, standbyModel: null } },
    { type: "loadshare", data: { model: null, load: "", units: 2, k: 1 } }]) {
    assert.equal(needsNoTime([...ends, shot, { id: "b", ...blank }]), false);
  }
  assert.equal(needsNoTime([...ends, shot, { id: "b", type: "component", data: { model: { distribution_id: "weibull" } } }]), false);
});

test("a figure typed as a chance of failing is kept as one", () => {
  assert.equal(oneShotModel({ chance: "90", how: "once", fails: true }).typed_as, "fails");
  assert.equal("typed_as" in oneShotModel({ chance: "90", how: "once" }), false);
});

test("a chance of failing is turned into a chance of working, without rounding noise", () => {
  assert.equal(otherChance("2"), "98%");
  assert.equal(otherChance("0.05%"), "99.95%");
  assert.equal(otherChance("99.7"), "0.3%");
  for (const bad of ["", "abc", "0", "100", "120"]) assert.equal(otherChance(bad), "");
});
