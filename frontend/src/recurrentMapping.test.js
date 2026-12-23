import test from "node:test";
import assert from "node:assert/strict";
import { guessRecurrentMapping, numericColumns, recordEndIssue, recurrentIssues } from "./recurrentMapping.js";

test("the end of record is guessed, not offered as a covariate", () => {
  const g = guessRecurrentMapping(["truck", "pump_failure_hours", "observed_to_hours"],
    { preview: [["HT-01", 907, 16400], ["HT-01", 1729, 16400]] });
  assert.deepEqual([g.i, g.x, g.tr], ["truck", "pump_failure_hours", "observed_to_hours"]);
  const h = guessRecurrentMapping(["compressor", "failure_hours", "records_end_hours"],
    { dtypes: ["object", "int64", "int64"] });
  assert.deepEqual([h.i, h.x, h.tr], ["compressor", "failure_hours", "records_end_hours"]);
  for (const name of ["tr", "End of record", "test_end", "Observed until", "recordsEnd"]) {
    assert.equal(guessRecurrentMapping(["id", "time", name], { dtypes: ["object", "float64", "float64"] }).tr, name);
  }
});

test("a text column is never guessed as a time", () => {
  const g = guessRecurrentMapping(["unit", "site", "failure_hours", "trial_end_hours", "failure_mode"],
    { preview: [["PD-01", "Coastal", 15, 4000, "bearing"]] });
  assert.deepEqual([g.i, g.x, g.tr, g.mode], ["unit", "failure_hours", "trial_end_hours", "failure_mode"]);
  // Only text columns: no time is guessed rather than a wrong one.
  const t = guessRecurrentMapping(["system", "site"], { preview: [["A", "North"]] });
  assert.equal(t.x, "");
  assert.equal(t.tr, "");
});

test("no end column: tr stays empty", () => {
  const g = guessRecurrentMapping(["system", "hours"], { preview: [["A", 10]] });
  assert.deepEqual([g.i, g.x, g.tr], ["system", "hours", ""]);
});

test("numericColumns reads dtypes, else the preview", () => {
  assert.deepEqual(numericColumns(["a", "b"], { dtypes: ["int64", "object"] }), [true, false]);
  assert.deepEqual(numericColumns(["a", "b"], { preview: [[1, "x"], [null, "y"]] }), [true, false]);
});

test("savedRecurrentMapping: a dataset's last repairable reading, only while its columns are there", async () => {
  const { savedRecurrentMapping } = await import("./recurrentMapping.js");
  const saved = { mapping: { i: "truck", x: "hours", tr: "observed_to_hours", z: ["site"] }, unit: "Hours", model_name: "Trucks" };
  const got = savedRecurrentMapping(saved, ["truck", "hours", "observed_to_hours", "site"]);
  assert.equal(got.mapping.tr, "observed_to_hours");
  assert.deepEqual(got.mapping.z, ["site"]);
  assert.equal(got.unit, "Hours");
  assert.equal(got.from, "Trucks");
  assert.equal(savedRecurrentMapping(saved, ["truck", "hours"]), null);
  assert.equal(savedRecurrentMapping(null, ["truck"]), null);
});

test("a typed end of test stands in for the end of record", () => {
  const map = { i: "unit", x: "hours" };
  assert.equal(recurrentIssues(map)[0].row, "tr");
  assert.deepEqual(recurrentIssues(map, "", "1000"), []);
  assert.equal(recordEndIssue(""), null);
  assert.equal(recordEndIssue("1000"), null);
  assert.equal(recordEndIssue("-5"), "Enter the time the test stopped, above 0.");
  assert.equal(recordEndIssue("abc"), "Enter the time the test stopped, above 0.");
});

test("a reading with every row as one stream fits as one system", async () => {
  const { recurrentFields, recurrentMappingFromReading } = await import("./recurrentMapping.js");
  const r = { x: "fleet_hours", i: "", c: "", all_failed: true, one_stream: true, unit: "hours" };
  const out = recurrentMappingFromReading(r, {}, 48);
  assert.equal(out.missing, null);
  assert.equal(out.mapping.one_stream, true);
  assert.deepEqual(recurrentFields(out.mapping).find(([k]) => k === "one_stream"), ["one_stream", "true"]);
  assert.equal(recurrentIssues(out.mapping, "", "216000").length, 0);
});

test("a dataset's own end of record stands in for a typed one", () => {
  const map = { i: "", one_stream: true, x: "fleet_hours" };
  assert.equal(recurrentIssues(map, "", "").some((i) => i.row === "tr"), true);
  assert.equal(recurrentIssues(map, "", "", 216000).some((i) => i.row === "tr"), false);
});

test("a model fitted to one stream of events is refitted as one stream, with no item column asked for", async () => {
  const { savedRecurrentMapping, readingWithRecurrentMapping, recurrentMappingFromReading } = await import("./recurrentMapping.js");
  const { emptyReading } = await import("./datasetReading.js");
  const kept = savedRecurrentMapping({ mapping: { i: "", x: "hours", one_stream: true }, unit: "Hours" }, ["defect", "hours"]);
  assert.equal(kept.mapping.one_stream, true);
  const reading = readingWithRecurrentMapping({ ...emptyReading(), x: "hours", i: "defect" }, kept);
  assert.equal(reading.one_stream, true);
  assert.equal(reading.i, "");
  const derived = recurrentMappingFromReading(reading, {}, 10);
  assert.equal(derived.mapping.one_stream, true);
  assert.equal(savedRecurrentMapping({ mapping: { i: "", x: "hours" } }, ["hours"]), null); // neither: nothing to go by
});
