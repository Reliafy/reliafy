// Run with: node --test src/
// The answer a calculated diagram leads with, as one line to keep beside the next.
import { test } from "node:test";
import assert from "node:assert/strict";
import { shownAnswer } from "./shownAnswer.js";
import { rbdKeyFigures } from "../../../rbdCalcText.js";

const repairable = (more = {}) => ({ kind: "repairable", availability_basis: "exact", steady_state_availability: 0.89151, long_run_method: { route: "exact" }, has_simulation: false, ...more });

test("an availability says what it is over and how it was found", () => {
  assert.deepEqual(shownAnswer(repairable(), { unit: "Days" }), { value: "89.15%", over: "in the long run", method: "exact", range: null });
  const exact = { status: "ok", window: 1825, mission_availability: 0.89172, method: { mission_availability: "numerical" } };
  assert.deepEqual(shownAnswer(repairable({ exact }), { unit: "Days", windowLabel: "5 years" }),
    { value: "89.17%", over: "over the first 5 years", method: "numerical", range: null });
  // A horizon whose figures aren't worked out: the long run, said as that.
  assert.equal(shownAnswer(repairable({ exact: { status: "on_request" } }), { unit: "Days", windowLabel: "5 years" }).over, "in the long run");
  // Only the simulation can answer, and it hasn't run.
  assert.equal(shownAnswer({ kind: "repairable", availability_basis: "simulation", has_simulation: false }, {}), null);
  assert.deepEqual(shownAnswer(repairable({ safety: { pfd_avg: 0.0042, sil: 2 } }), {}), { value: "0.0042", over: "PFDavg, SIL 2", method: null, range: null });
});

test("a reliability is the one at the time asked, off the result's own points only", () => {
  const result = { kind: "rbd", time: [0, 500, 1000], system: { sf: [1, 0.95, 0.9] } };
  assert.deepEqual(shownAnswer(result, { unit: "Hours", t: 500 }), { value: "95%", over: "over the first 500 hours", method: "exact", range: null });
  assert.equal(shownAnswer(result, { unit: "Hours", t: 700 }), null);
  assert.equal(shownAnswer(null), null);
});

test("the answer before is the key figure after the answer", () => {
  const before = { label: "Before, over the first 500 hours", value: "91%", hint: "Changed since: MTTF 900 h, not 700 h, on Pump" };
  const { tiles, rows } = rbdKeyFigures({ unit: "Hours", t: 500, r: 0.95, mttf: 4000, blife: { b10: 900, b50: 3000 }, before });
  assert.deepEqual(tiles.map((t) => t.key), ["answer", "before", "mttf", "b10"]);
  assert.equal(tiles[1].value, "91%");
  assert.ok(rows.some((r) => r.label === "B50 life")); // the one it displaced is in Details
});
