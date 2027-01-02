import { test } from "node:test";
import assert from "node:assert/strict";
import { askedText, fitAddress, forgetFitSetup, isSetupKept, keepFitSetup, keptFitSetup, sameSetup, setupReading } from "./fitMemory.js";

const tab = () => {
  const data = new Map();
  return { getItem: (k) => data.get(k) ?? null, setItem: (k, v) => data.set(k, String(v)) };
};
const reading = setupReading({ mapping: { x: "hours", c: "censored" }, z: ["site"], itemTimeline: false });
const on = { reading, asked: "" };
const START = { distribution: "weibull", fitOpts: {}, method: "mle" };
const SET = { distribution: "weibull", fitOpts: { lfp: true, fixed: { beta: 2 } }, coxOpts: {}, unit: "", useZ: false, covariates: [], method: "mle", prior: null };

test("a fit's set-up comes back for its dataset, and only for it", () => {
  const store = tab();
  keepFitSetup("d1", SET, START, on, store);
  assert.deepEqual(keptFitSetup("d1", on, store), SET);
  assert.equal(isSetupKept("d1", SET, on, store), true);
  assert.equal(isSetupKept("d1", { ...SET, unit: "hours" }, on, store), false);
  assert.equal(keptFitSetup("d2", on, store), null);
  forgetFitSetup("d1", store);
  assert.equal(keptFitSetup("d1", on, store), null);
});

test("nothing chosen is nothing kept: an option ticked and unticked again, or a model the page picked", () => {
  const store = tab();
  keepFitSetup("d1", SET, START, on, store);
  keepFitSetup("d1", { ...SET, fitOpts: { lfp: false, fixed: {}, how: "" } }, START, on, store);
  assert.equal(keptFitSetup("d1", on, store), null);
  keepFitSetup("d1", { ...SET, distribution: "kaplan_meier", fitOpts: {} }, { ...START, distribution: "kaplan_meier" }, on, store);
  assert.equal(keptFitSetup("d1", on, store), null);
  assert.equal(sameSetup({ lfp: false }, {}), true);
  assert.equal(sameSetup({ lfp: true }, {}), false);
});

test("a dataset read another way since starts afresh: the columns the set-up names may be gone", () => {
  const store = tab();
  keepFitSetup("d1", SET, START, on, store);
  const other = setupReading({ mapping: { x: "days", c: "censored" }, z: ["site"], itemTimeline: false });
  assert.equal(keptFitSetup("d1", { reading: other, asked: "" }, store), null);
});

test("an address that asks for a fit of its own gets it, not the set-up kept from another", () => {
  const store = tab();
  const asked = askedText({ distribution: "weibull", options: { how: "MPP" } });
  assert.equal(askedText({ distribution: null, options: null }), "");
  keepFitSetup("d1", SET, START, on, store);
  assert.equal(keptFitSetup("d1", { reading, asked }, store), null);
  // Begun from that address, it comes back there.
  keepFitSetup("d1", SET, START, { reading, asked }, store);
  assert.deepEqual(keptFitSetup("d1", { reading, asked }, store), SET);
  assert.deepEqual(keptFitSetup("d1", on, store), SET);
});

test("no storage (a private window): nothing kept, nothing thrown", () => {
  const broken = { getItem: () => null, setItem: () => { throw new Error("blocked"); } };
  keepFitSetup("d1", SET, START, on, broken);
  assert.equal(isSetupKept("d1", SET, on, broken), false);
});

test("the address names the dataset while it's being fitted, and keeps where to go after", () => {
  assert.equal(fitAddress({ pathname: "/models/new", search: "?mode=saved" }, "d1"), "/models/new?dataset=d1");
  assert.equal(fitAddress({ pathname: "/models/new", search: "?then=forecast&fleet=Pumps" }, "d1"),
    "/models/new?then=forecast&fleet=Pumps&dataset=d1");
  // Already there: what else it asks for stays.
  assert.equal(fitAddress({ pathname: "/models/new", search: "?dataset=d1&dist=weibull&how=MPP" }, "d1"),
    "/models/new?dataset=d1&dist=weibull&how=MPP");
  assert.equal(fitAddress({ pathname: "/models/new", search: "?dataset=d1&auto=1" }, "d2"), "/models/new?dataset=d2");
});
