import { test } from "node:test";
import assert from "node:assert/strict";
import { heldSaidBeside, methodLines, methodText } from "./covariateMethod.js";

const PH = "The changing load_pct is applied as proportional hazards: at each moment the failure rate is the one for the load_pct then.";
const PUMP = { label: "Pump", method: PH, held: ["load_pct 50% is held at 60%, the lowest in the model's data, for 8 of every 24 hours"] };

test("one line per block: the method, then what is held", () => {
  assert.deepEqual(methodText(PUMP), {
    label: "Pump",
    words: `${PH} load_pct 50% is held at 60%, the lowest in the model's data, for 8 of every 24 hours.`,
  });
  assert.equal(methodText({ label: "Fan", method: PH, held: [] }).words, PH);
  // Held only (a model whose family isn't known): the held line alone.
  assert.equal(methodText({ label: "Fan", method: null, held: ["x 1 is held at 2, the lowest in the model's data"] }).words,
    "x 1 is held at 2, the lowest in the model's data.");
});

test("blocks with nothing to say are left out, and each block once", () => {
  const got = methodLines([PUMP, { label: "Fan", method: null, held: [] }, PUMP, null]);
  assert.deepEqual(got.map((c) => c.label), ["Pump"]);
  assert.deepEqual(methodLines(undefined), []);
});

test("a held warning already said beside the answer isn't repeated", () => {
  const w = "Pump: load_pct goes below 60%, the lowest in the model's data, from t = 16: it's held at 60% there.";
  assert.equal(heldSaidBeside(w, [PUMP]), true);
  assert.equal(heldSaidBeside(w, [{ ...PUMP, held: [] }]), false);
  assert.equal(heldSaidBeside("Fan: something else", [PUMP]), false);
});
