import { test } from "node:test";
import assert from "node:assert/strict";
import { aheadNames, blockAxis, trialsCsvRows, trialsModels, trialsRows } from "./trialsResults.js";

const r = {
  unit: "Trials", model: { id: "crow_amsaa", name: "Crow-AMSAA (NHPP)" }, gof: [{ id: "aic", value: 20.66 }],
  trials: {
    blocks: [{ block: 1, name: "Mk 1", trials: 20, failures: 8, observed: 0.6, fitted: 0.58, ci: [0.41, 0.85] },
      { block: 2, name: "Mk 2", trials: 20, failures: 5, observed: 0.75, fitted: 0.8, ci: [0.72, 0.9] }],
    ahead: [{ block: 3, name: null, trials: 20, failures: null, observed: null, fitted: 0.84, ci: null }],
    others: [{ id: "goel_okumoto", name: "Goel-Okumoto (NHPP)", aic: 20.12, delta: -0.54, fitted: [0.61, 0.73, 0.82] },
      { id: "inflection_s", name: "Inflection S-shaped (NHPP)", reason: "couldn't be fitted to this data" }],
  },
};

test("the blocks ahead carry on the names that count up", () => {
  assert.deepEqual(aheadNames(["Configuration 4", "Configuration 5"], 2), ["Configuration 6", "Configuration 7"]);
  assert.deepEqual(aheadNames(["4", "5"], 1), ["6"]);
  assert.deepEqual(aheadNames(["Alpha", "Beta"], 2), ["Block 3", "Block 4"]);
  assert.deepEqual(aheadNames(["Mk 1", "Rev 2"], 1), ["Block 3"]);
});

test("a row a block, then the ones ahead", () => {
  assert.deepEqual(trialsRows(r).map((b) => [b.name, b.ahead, b.fitted]), [["Mk 1", false, 0.58], ["Mk 2", false, 0.8], ["Mk 3", true, 0.84]]);
  assert.deepEqual(trialsRows({ unit: "Hours" }), []);
  assert.deepEqual(trialsCsvRows(r)[3], ["Mk 3", 20, "", "", 0.84, "", ""]);
});

test("the growth models side by side, lowest AIC first, one that can't be fitted last with its reason", () => {
  const rows = trialsModels(r);
  assert.deepEqual(rows.map((m) => m.name), ["Goel-Okumoto", "Crow-AMSAA", "Inflection S-shaped"]);
  assert.deepEqual(rows[1].fitted, [0.58, 0.8, 0.84]);
  assert.equal(rows[1].own, true);
  assert.match(rows[2].reason, /couldn't be fitted/);
  assert.deepEqual(trialsModels({}), []);
});

test("the axis says the word the names share once", () => {
  assert.deepEqual(blockAxis(trialsRows(r)), { title: "Mk", ticks: ["1", "2", "3"] });
  assert.deepEqual(blockAxis([{ name: "Alpha" }, { name: "Block 2" }]), { title: "Block of trials", ticks: ["Alpha", "Block 2"] });
  assert.deepEqual(blockAxis([{ name: "1" }, { name: "2" }]), { title: "Block of trials", ticks: ["1", "2"] });
});
