import { test } from "node:test";
import assert from "node:assert/strict";
import { agedBy, agesLine, counterName, unitKey } from "./addCounter.js";

const rows = new Map([
  ["set", { type: "pos", kids: ["eng", "st", "pump"], ref: { name: "Gen set" } }],
  ["eng", { type: "pos", kids: [], ref: { name: "Engine" } }],
  ["st", { type: "pos", kids: [], ref: { name: "Starter motor" } }],
  ["pump", { type: "pos", kids: ["seal"], ref: { name: "Fuel pump" } }],
  ["seal", { type: "pos", kids: [], ref: { name: "Seal" } }],
]);

test("a counter on the asset ages the parts below with a life in its unit (#1006)", () => {
  const models = [{ position_id: "eng", unit: "Hours" }, { position_id: "st", unit: "starts" }, { position_id: "seal", unit: "hours" }];
  const got = agedBy({ rootKey: "set", unit: "hours", rows, models });
  assert.deepEqual(got.ages.map((x) => x.name), ["Engine", "Seal"]);
  assert.equal(agesLine(got, "hours", "Gen set"), "It ages Engine and Seal: their lives are in hours.");
  const starts = agedBy({ rootKey: "set", unit: "starts", rows, models });
  assert.equal(agesLine(starts, "starts", "Gen set"), "It ages Starter motor: its life is in starts.");
});

test("a part under a nearer counter in the unit keeps reading that one", () => {
  const models = [{ position_id: "eng", unit: "hours" }, { position_id: "seal", unit: "hours" }];
  const counters = [{ position_id: "pump", unit: "hours" }];
  const got = agedBy({ rootKey: "set", unit: "hours", rows, models, counters });
  assert.deepEqual(got.ages.map((x) => x.name), ["Engine"]);
  assert.deepEqual(got.own.map((x) => x.name), ["Seal"]);
  assert.match(agesLine(got, "hours", "Gen set"), /Seal has a nearer hours counter and keeps reading it\./);
});

test("nothing in the unit yet says so; names and keys", () => {
  assert.match(agesLine(agedBy({ rootKey: "set", unit: "landings", rows }), "landings", "Gen set"), /^Nothing at or below Gen set has a life in landings/);
  assert.equal(counterName("hours"), "Hour meter");
  assert.equal(counterName("flight hours"), "Flight hours counter");
  assert.equal(unitKey("Start"), "starts");
});

test("a counter on an asset that's a location ages the positions there", () => {
  const set = new Map([
    ["g3", { type: "loc", kids: ["eng", "st"], ref: { name: "G-3" } }],
    ["eng", { type: "pos", kids: ["inj"], ref: { name: "Engine" } }],
    ["inj", { type: "pos", kids: [], ref: { name: "Injector" } }],
    ["st", { type: "pos", kids: [], ref: { name: "Starter motor" } }],
  ]);
  const models = [{ position_id: "eng", unit: "hours" }, { position_id: "inj", unit: "hours" }, { position_id: "st", unit: "starts" }];
  assert.deepEqual(agedBy({ rootKey: "g3", unit: "hours", rows: set, models }).ages.map((x) => x.name), ["Engine", "Injector"]);
  const own = agedBy({ rootKey: "g3", unit: "starts", rows: set, models, counters: [{ position_id: "st", unit: "starts" }] });
  assert.deepEqual(own.own.map((x) => x.name), ["Starter motor"]);
});
