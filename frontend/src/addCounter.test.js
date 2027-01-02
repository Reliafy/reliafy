import { test } from "node:test";
import assert from "node:assert/strict";
import { aCounter, agedBy, agesLine, byUse, counterName, counterOfferWords, needsCounter, notAged, notAgedLine, startUnit, unitKey } from "./addCounter.js";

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

test("flight and running hours are hours; a counter says which lives it doesn't age", () => {
  const rows = new Map([
    ["ac", { type: "loc", kids: ["e1", "g1", "g2"] }],
    ["e1", { type: "pos", kids: [], ref: { name: "Engine 1" } }],
    ["g1", { type: "pos", kids: [], ref: { name: "Gear leg 1" } }],
    ["g2", { type: "pos", kids: [], ref: { name: "Gear leg 2" } }],
  ]);
  const models = [{ position_id: "e1", unit: "flight hours" }, { position_id: "g1", unit: "landings" }, { position_id: "g2", unit: "Landings" }];
  assert.deepEqual(agedBy({ rootKey: "ac", unit: "hours", rows, models }).ages.map((x) => x.key), ["e1"]);
  const left = notAged({ rootKey: "ac", unit: "hours", rows, models });
  assert.equal(notAgedLine(left), "Gear leg 1 and Gear leg 2 have lives in landings: this counter doesn't age them; add a landings counter too.");
  // A landings counter on the asset already: nothing left to say.
  assert.deepEqual(notAged({ rootKey: "ac", unit: "hours", rows, models, counters: [{ position_id: "ac", unit: "landings" }] }), []);
});

test("pickers read hours as running hours, saving hours", async () => {
  const { unitChoices } = await import("./lifeUnits.js");
  assert.deepEqual(unitChoices(["hours", "landings"]), [{ value: "hours", label: "running hours" }, { value: "landings", label: "landings" }]);
});

test("FLT-J02: the add-counter dialog's optional First reading (a value and its day)", async () => {
  const { firstReading } = await import("./addCounter.js");
  assert.deepEqual(firstReading("", "2026-11-30", "2026-12-06"), { reading: null, error: null, field: null });
  assert.deepEqual(firstReading("6,100", "2026-11-30", "2026-12-06"), { reading: { value: 6100, on: "2026-11-30" }, error: null, field: null });
  assert.deepEqual(firstReading("0", "2026-12-06", "2026-12-06").reading, { value: 0, on: "2026-12-06" });
  assert.equal(firstReading("-3", "2026-11-30").field, "value");
  assert.equal(firstReading("abc", "2026-11-30").field, "value");
  assert.equal(firstReading("6100", "").field, "on");
  assert.equal(firstReading("6100", "2026-12-07", "2026-12-06").field, "on");
  // The dialog saves it as the counter's first reading (the reading event Record makes), after the point.
  const { readFileSync } = await import("node:fs");
  const src = readFileSync(new URL("./views/MaintenancePosition.jsx", import.meta.url), "utf8");
  assert.match(src, /const takesFirst = counter && f\.source === "manual";/);
  assert.match(src, /if \(firstGot\.reading\) await recordMeasurementReading\(point\.id, firstGot\.reading\.value, firstGot\.reading\.on\);/);
  assert.match(src, /<Field label="First reading" optional/);
});

test("a new counter starts on the unit the lives there are in", () => {
  const units = ["hours", "flight hours", "landings", "starts", "km"];
  const models = [{ position_id: "eng", unit: "Hours" }, { position_id: "axle", unit: "km" }, { position_id: "tyre", unit: "km" }];
  assert.equal(startUnit({ rootKey: "eng", models, units }), "hours"); // its own life first
  assert.equal(startUnit({ rootKey: "set", models, units }), "km"); // else the most lives below
  // A unit counted there already isn't offered again; a calendar life needs no counter.
  assert.equal(startUnit({ rootKey: "set", models, counters: [{ position_id: "set", unit: "km" }], units }), "hours");
  assert.equal(startUnit({ rootKey: "set", models: [{ position_id: "seal", unit: "days" }], units }), "");
  assert.equal(startUnit({ rootKey: "wing", models: [{ position_id: "wing", unit: "Flight Hours" }], units }), "flight hours");
});

test("a task by use with nothing to count it: the words, and the button that adds one", () => {
  assert.equal(aCounter("hours"), "an hours counter");
  assert.equal(aCounter("Landings"), "a landings counter");
  assert.equal(aCounter("engine starts"), "an engine starts counter");
  assert.deepEqual(counterOfferWords("hours", "Pump 1"), {
    why: "No hours counter on Pump 1, so it has no due date and won't come up by itself.", add: "Add an hours counter…" });
  // A second limit by the calendar still brings it up, so it isn't said to have no due date.
  assert.equal(counterOfferWords("hours", "Pump 1", { byDate: true }).why,
    "No hours counter on Pump 1, so its hours aren't counted and it comes due by date only.");
  assert.equal(counterOfferWords("hours", "Pump 1", { would: true }).why, "No hours counter on Pump 1, so this would have no due date.");
  assert.equal(counterOfferWords("hours", "Pump 1", { byDate: true, would: true }).why,
    "No hours counter on Pump 1, so its hours wouldn't be counted and this would come due by date only.");
  assert.match(counterOfferWords("km", "").why, /^No km counter on this position,/);
  // Asked only where a limit says its unit isn't counted, and nothing else dates the task.
  const limits = [{ next_due: null, note: "needs an hours counter on the position", needs_counter: "hours" }];
  assert.equal(needsCounter({ next_due: null, limits }), "hours");
  assert.equal(needsCounter({ next_due: "2027-01-13", limits: [...limits, { next_due: "2027-01-13" }] }), null);
  assert.equal(needsCounter({ next_due: null, limits: [{ next_due: null, note: "needs counter readings" }] }), null);
  assert.equal(needsCounter(null), null);
});

test("an interval by use needs something to count it; a calendar one doesn't", () => {
  assert.ok(["hours", "Hours", "flight hours", "cycles", "km"].every(byUse));
  assert.ok(![ "days", "weeks", "Months", "years", "", null].some(byUse));
});
