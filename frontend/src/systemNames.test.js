import { test } from "node:test";
import assert from "node:assert/strict";
import { apart, systemNoun } from "./systemNames.js";
import { apartWords, ratePoints, recurrentAnswer } from "./recurrentResults.js";

const rows = (...ids) => ids.map((system, i) => ({ system, failures: 10 + i, time: 50000, rate: (10 + i) / 50000, ci: [1e-4, 4e-4], p_value: 0.5, halves: [5, 5 + i] }));

test("a system is called what its column is called, where that's a word", () => {
  assert.equal(systemNoun({ system_name: "part" }), "part");
  assert.equal(systemNoun({ system_name: "Tail_No" }), "tail");
  assert.equal(systemNoun({ system_name: "Unit ID" }), "unit");
  for (const name of [undefined, "", "i", "col_3", "x"]) assert.equal(systemNoun({ system_name: name }), "system");
});

test("names in words, or dates, are different things; serials and letters are units of one", () => {
  const is = (...ids) => apart({ system_rates: rows(...ids) });
  assert.equal(is("fuel pump", "weather radar", "air cycle machine"), true);
  assert.equal(is("2026-01", "2026-02", "2026-03"), true);
  assert.equal(is("Jan", "Feb", "Mar"), true);
  assert.equal(is("Q1 2026", "Q2 2026"), true);
  assert.equal(is("Pump A", "Pump B"), false);
  assert.equal(is("SN-0412", "SN-0413"), false);
  assert.equal(is("401", "402"), false);
  assert.equal(is("fuel pump"), false);
  // Units added by number have no names of their own.
  assert.equal(apart({ system_rates: rows("fuel pump", "radar"), event_free: { n: 3 } }), false);
  assert.equal(apart({}), false);
});

test("different things: each one's rate comes before the one of them all, on the table's scale", () => {
  const r = { model: { id: "hpp" }, unit: "Flight hours", system_name: "part", n_systems: 2, n_events: 21, mtbf: 4760,
    system_rates: rows("fuel pump", "weather radar") };
  assert.equal(apartWords(r), "failure rate by part 0.2 to 0.22 per 1,000 flight hours");
  const parts = recurrentAnswer(r);
  assert.deepEqual(parts.slice(0, 3), ["Constant failure rate", "failure rate by part 0.2 to 0.22 per 1,000 flight hours", "all together: MTBF now 4,760 flight hours"]);
  const serials = { ...r, system_rates: rows("401", "402") };
  assert.equal(apartWords(serials), null);
  assert.equal(recurrentAnswer(serials)[1], "MTBF now 4,760 flight hours");
});

test("the chart's points: each rate with its range, and the average of them all, units with no failures counted", () => {
  const r = { unit: "hours", system_rates: rows("401", "402") };
  const p = ratePoints(r);
  assert.deepEqual([p.per, p.names], ["per 1,000 hours", ["401", "402"]]);
  assert.deepEqual([p.rate, p.lo, p.hi].map((v) => v.map((x) => Math.round(x * 1000) / 1000)), [[0.2, 0.22], [0.1, 0.1], [0.4, 0.4]]);
  assert.ok(Math.abs(p.all - 0.21) < 1e-9);
  assert.ok(Math.abs(ratePoints({ ...r, event_free: { n: 2 } }).all - 0.105) < 1e-9);
  assert.equal(p.words[0], "10 in 50,000, 0.1–0.4");
  assert.equal(ratePoints({ unit: "hours", system_rates: rows("401") }), null);
  assert.equal(ratePoints({ system_rates: rows(...Array.from({ length: 25 }, (_, i) => `S${i}`)) }), null);
  assert.equal(ratePoints({}), null);
});
