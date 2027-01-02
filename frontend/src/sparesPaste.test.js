import { test } from "node:test";
import assert from "node:assert/strict";
import { eachOf, lacking, rateBasis, readList, readParts, readWords, typedPart } from "./sparesPaste.js";

const read = (text, patch = {}) => {
  const list = readList(text);
  return { list, ...readParts(list, patch.mapping || list.mapping, { ...list, ...patch }) };
};

test("a list with headings: each column found by its name, the units from the heading or the cell", () => {
  const { list, parts, skipped } = read(
    "Part\tPart no\tFitted\tMTBF (h)\tLead time (wks)\tStock on hand\tSite\n"
    + "Fan belt\tFB-12\t50\t14,000\t3\t2\tNorth\nDoor roller\tDR-4\t32\t4.5 years\t30 days\t\tNorth\n");
  assert.deepEqual(list.mapping, ["name", "name_also", "units", "mtbf", "lead_time", "stock", ""]);
  assert.deepEqual([list.mtbfUnit, list.leadUnit], ["hours", "weeks"]);
  assert.deepEqual(parts, [
    { row: 2, name: "Fan belt (FB-12)", units: 50, stock: 2, mtbf: 14000, mtbfUnit: "hours", lead: 3, leadUnit: "weeks" },
    { row: 3, name: "Door roller (DR-4)", units: 32, stock: null, mtbf: 4.5, mtbfUnit: "years", lead: 30, leadUnit: "days" }]);
  assert.deepEqual(skipped, []);
});

test("no headings: the name, then units, MTBF, lead time and stock in that order; a comma or a semicolon will do", () => {
  const { list, parts } = read("Fan belt,50,14000,3,2\nDoor roller,32,40000,5,1");
  assert.deepEqual(list.mapping, ["name", "units", "mtbf", "lead_time", "stock"]);
  assert.deepEqual(parts.map((p) => [p.row, p.name, p.units, p.mtbf, p.lead, p.stock]), [[1, "Fan belt", 50, 14000, 3, 2], [2, "Door roller", 32, 40000, 5, 1]]);
  assert.equal(read("Fan belt;50;14000;3;2").parts.length, 1);
});

test("a material number alone is the part's name; stock code isn't the stock", () => {
  const { list, parts } = read("Stock code\tQty\tMTBF\tDelivery (weeks)\tSOH\n100234\t4\t9000\t6\t0");
  assert.deepEqual(list.mapping, ["name", "units", "mtbf", "lead_time", "stock"]);
  assert.deepEqual([parts[0].name, parts[0].stock], ["100234", 0]);
});

test("a failure rate in place of the MTBF, counted as its heading says", () => {
  const rate = (heading, v) => read(`Part\tUnits\t${heading}\tLead time (weeks)\nFan belt\t50\t${v}\t3`).parts[0];
  assert.deepEqual([rate("Failure rate (per million hours)", "80").mtbf, rate("FPMH", "80").mtbfUnit], [12500, "hours"]);
  assert.equal(rate("FIT", "80000").mtbf, 12500);
  assert.deepEqual([rate("Failures per year", "0.5").mtbf, rate("Failures per year", "0.5").mtbfUnit], [2, "years"]);
  assert.equal(rate("Failure rate", "0.0001").mtbf, 10000);
  assert.deepEqual(["Rate /1e6 h", "Failure rate", "rate per month", "FITs"].map(rateBasis), ["million", "hour", "month", "billion"]);
});

test("a row that can't be read is left out by its number and name, with why", () => {
  const { parts, skipped } = read("Part\tUnits\tMTBF (h)\tLead time (weeks)\tIn stock\n"
    + "Fan belt\t50\t14000\t3\t2\nChain\t2.5\t14000\t3\t2\nPulley\t4\tTBC\t3\t2\nGuard\t4\t\t3\t2\nHose\t4\t9000\t\t2\n"
    + "\t4\t9000\t3\t2\nfan belt\t9\t9000\t3\t2\nValve\t4\t9000\t3\tnone\nLamp\t\t9000\t3\t1\nSeal\t4\t9000\t0\t1");
  assert.equal(parts.length, 1);
  assert.deepEqual(skipped.map((s) => [s.row, s.name, s.why]), [
    [3, "Chain", "the units “2.5” isn't a whole number of 1 or more"],
    [4, "Pulley", "the MTBF “TBC” isn't a number above 0"],
    [5, "Guard", "no MTBF or failure rate"],
    [6, "Hose", "no lead time"],
    [7, "", "no part name"],
    [8, "fan belt", "the same part as row 2"],
    [9, "Valve", "the stock “none” isn't a number of 0 or more"],
    [10, "Lamp", "no number of units"],
    [11, "Seal", "the lead time “0” isn't a number above 0"]]);
  assert.equal(readWords({ parts, skipped }), "1 part read; 9 rows not read");
  assert.equal(readWords({ parts: [1, 2], skipped: [] }), "2 parts read");
});

test("the units picked in the pane count where neither the heading nor the cell says one", () => {
  const { parts } = read("Fan belt\t50\t14\t2 years\t2\nDoor roller\t32\t20\t5\t1", { mtbfUnit: "months", leadUnit: "days" });
  assert.deepEqual(parts.map((p) => [p.mtbf, p.mtbfUnit, p.lead, p.leadUnit]), [[14, "months", 24, "months"], [20, "months", 5, "days"]]);
});

test("a part becomes what would have been typed for it, on the form's own running and service level", () => {
  const [part] = read("Fan belt,50,14000,3,2").parts;
  const like = { runPer: "day", runHours: "16", horizon: "6", horizonUnit: "months", spares: { service_level: 0.98, lead_time: "9" } };
  const { form, model, body, problem } = typedPart(part, like, "2026-12-23");
  assert.equal(problem, null);
  assert.deepEqual([form.partName, form.units, form.partUnit, form.runPer, form.runHours], ["Fan belt", "50", "hours", "day", "16"]);
  assert.deepEqual(form.spares, { lead_time: "3", lead_time_unit: "weeks", stock: "2", service_level: 0.98 });
  assert.deepEqual(model.params, [{ name: "failure_rate", value: 1 / 14000 }]);
  assert.deepEqual([body.units, body.running, body.spares, body.part.unit], [50, { hours: 16, per: "day" }, form.spares, "hours"]);
  // What stops the form stops the list: the hours a day not said.
  assert.match(typedPart(part, { ...like, runHours: "" }).problem, /Enter the hours it runs a day/);
  assert.equal(typedPart({ ...part, stock: null }).form.spares.stock, undefined);
});

test("a list past the most the table holds says how many rows weren't read", () => {
  const list = readList(Array.from({ length: 130 }, (_, i) => `Part ${i}\t1\t9000\t3\t1`).join("\n"));
  assert.deepEqual([list.rows.length, list.cut], [100, 30]);
  assert.deepEqual(readList("").rows, []);
});

test("eachOf keeps the order, a few at a time, and one that fails doesn't stop the rest", async () => {
  let running = 0;
  let most = 0;
  const done = [];
  const out = await eachOf([5, 1, 3, 0, 2], async (n) => {
    running += 1;
    most = Math.max(most, running);
    await new Promise((r) => { setTimeout(r, n); });
    running -= 1;
    if (n === 0) throw new Error("no answer");
    return n * 10;
  }, { at: 2, onDone: (n) => done.push(n) });
  assert.deepEqual(out, [{ value: 50 }, { value: 10 }, { value: 30 }, { error: "no answer" }, { value: 20 }]);
  assert.equal(most, 2);
  assert.deepEqual(done, [1, 2, 3, 4, 5]);
});

test("a column the list can't be read without is named, once", () => {
  assert.deepEqual(lacking(readList("Part\tMTBF\tRemarks\nFan belt\t14000\tok").mapping), ["Units", "Lead time"]);
  assert.deepEqual(lacking(["name", "units", "rate", "lead_time"]), []);
  assert.deepEqual(lacking(["", ""]), ["Part", "Units", "MTBF or Failure rate", "Lead time"]);
});
