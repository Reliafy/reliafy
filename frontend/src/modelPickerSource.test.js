import { test } from "node:test";
import assert from "node:assert/strict";
import { exponentialMean, meanLooksLikeRate, numberEntryError, pickerStartSource, smallRateText, sourceLikeOthers, readEntry, typicalLife } from "./modelPickerSource.js";
import { logMeanOf, medianOf, staleSource, stillToEnter, typedModel, unitFromWords } from "./modelPickerSource.js";

test("the picker reopens on the tab the user chose, not Mean (NET-J04)", () => {
  // A new RBD block: Mean first, as before.
  assert.equal(pickerStartSource({ meanEntry: "Mean life, MTBF" }), "mean");
  // Two failure modes ticked then unticked, after picking Type parameters: back on Type parameters.
  assert.equal(pickerStartSource({ meanEntry: "Mean life, MTBF", initialSource: "params" }), "params");
  // A typed model with parameters opens on them; a saved one on Saved model.
  const typed = { source: "params", distribution_id: "weibull",
    params: [{ name: "alpha", value: 100 }, { name: "beta", value: 2 }] };
  assert.equal(pickerStartSource({ meanEntry: "Mean", value: typed }), "params");
  assert.equal(pickerStartSource({ meanEntry: "Mean", value: { source: "saved", modelId: "m1" } }), "saved");
  assert.equal(pickerStartSource({ oneShot: true, value: { kind: "per_demand" } }), "oneshot");
});

test("a block written by a script opens on the numbers it shows", () => {
  const params = [{ name: "alpha", value: 3200 }, { name: "beta", value: 2 }];
  const script = { kind: "parametric", distribution_id: "weibull", params };
  assert.equal(pickerStartSource({ meanEntry: "Mean life, MTBF", value: script }), "params");
  assert.deepEqual(typedModel(script), { ...script, source: "params" });
  // An exponential without the word opens on its mean, like a typed one.
  assert.equal(pickerStartSource({ meanEntry: "Mean", value: { distribution_id: "exponential", params: [{ name: "failure_rate", value: 0.01 }] } }), "mean");
  // Left alone: a saved model, a stand-in for a life nobody has given, no model.
  for (const m of [{ source: "saved", modelId: "m1" }, { placeholder: true, distribution_id: "exponential", params: [] }, null]) {
    assert.equal(typedModel(m), m);
  }
});

test("a typed exponential reopens as its mean where Mean is offered (NET-J07)", () => {
  // A repair saved as MTTR 240 h (rate 1/240): reopens on Mean showing 240, not "Failure rate λ",
  // so a 72 typed next is an MTTR of 72 h, not a rate of 72 per hour.
  const repair = { source: "params", distribution_id: "exponential", params: [{ name: "failure_rate", value: 1 / 240 }] };
  assert.equal(pickerStartSource({ meanEntry: "Mean repair time, MTTR", value: repair }), "mean");
  assert.ok(Math.abs(exponentialMean(repair) - 240) < 1e-9);
  // No Mean choice: the parameters, as before; the tab the user chose still wins.
  assert.equal(pickerStartSource({ value: repair }), "params");
  assert.equal(pickerStartSource({ meanEntry: "Mean", value: repair, initialSource: "params" }), "params");
  assert.equal(exponentialMean({ source: "params", distribution_id: "weibull", params: [] }), null);
  assert.equal(exponentialMean({ source: "params", distribution_id: "exponential", params: [{ name: "failure_rate", value: 0 }] }), null);
});

test("a safety function's block opens on its failure rate, the figure a certificate gives", () => {
  const rate = { source: "params", distribution_id: "exponential", params: [{ name: "failure_rate", value: 3e-6 }] };
  assert.equal(pickerStartSource({ meanEntry: "Mean time to a dangerous failure", rateFirst: true }), "params");
  assert.equal(pickerStartSource({ meanEntry: "Mean time to a dangerous failure", rateFirst: true, value: rate }), "params");
  assert.equal(pickerStartSource({ meanEntry: "Mean", rateFirst: true, value: { source: "saved", modelId: "m1" } }), "saved");
  // A new block beside others with a rate typed: the rate too.
  const nodes = [{ id: "a", type: "component", data: { model: rate } }, { id: "b", type: "component", data: {} }];
  assert.equal(sourceLikeOthers(nodes, "b", "mean", true), "params");
  assert.equal(sourceLikeOthers(nodes, "b", "mean"), "mean");
});

test("a source given for another life is asked about, until it's changed", () => {
  const was = { source: "params", distribution_id: "exponential", params: [{ name: "failure_rate", value: 3e-6 }] };
  const now = { source: "saved", modelId: "m1" };
  const at = (more) => staleSource({ source: "Valve datasheet", before: "Valve datasheet", wasModel: was, model: now, ...more });
  assert.match(at(), /for the life the block had before/);
  assert.equal(at({ source: "Proof tests 2024 to 2026" }), null);
  assert.equal(at({ model: { ...was, distribution: "Exponential" } }), null); // the same life, opened again
  assert.equal(at({ source: "", before: "" }), null);
  assert.equal(at({ wasModel: null }), null);
});

test("a half-typed number is refused, never read as the last number", () => {
  // "12 years" typed into the Mean box: "12e" stood there while the model kept 12 hours.
  for (const bad of ["12e", "12e+", "abc", "12 y ears", "1,00"]) {
    assert.equal(readEntry(bad, "hours", "mean"), null, bad);
    assert.match(numberEntryError(bad, "hours", "mean"), /or one with its unit \(like 11 years\)/);
  }
  for (const ok of ["", "  ", "105120", "105,120", "1.2e5", "0.000035", " 42 "]) assert.equal(numberEntryError(ok), null, ok);
  // A box that isn't a time or a rate (a shape), or a unit that isn't calendar time, takes the number alone.
  assert.match(numberEntryError("2 years"), /Type a number only/);
  assert.match(numberEntryError("2 years", "cycles", "mean"), /Type a number only/);
});

test("a supplier's figure goes in as quoted: years, per million hours, FIT", () => {
  const mean = (t, u = "hours") => readEntry(t, u, "mean");
  assert.deepEqual(mean("60000"), { value: 60000, note: null });
  assert.equal(mean("12 years").value, 12 * 365.25 * 24);
  assert.equal(mean("12 years").note, "12 years = 105,192 hours");
  assert.equal(mean("6mo", "days").value, 6 * 365.25 / 12);
  for (const t of ["35 per million hours", "35 FPMH", "35 failures per million hours", "35/10^6 h", "35e-6 per hour", "35,000 FIT"]) {
    assert.ok(Math.abs(mean(t).value - 1e6 / 35) < 1e-6, t);
  }
  assert.equal(mean("35 per million hours").note, "35 per million hours = a mean life of 28,571 hours");
  const rate = readEntry("35 per million hours", "hours", "rate");
  assert.ok(Math.abs(rate.value - 35e-6) < 1e-15);
  assert.equal(rate.note, "35 per million hours = 0.000035 per hour");
  assert.ok(Math.abs(readEntry("0.5 per year", "days", "rate").value - 0.5 / 365.25) < 1e-15);
  // A scale is a time, not a rate.
  assert.equal(readEntry("35 per million hours", "hours", "time"), null);
  assert.equal(readEntry("2 years", "hours", "time").value, 2 * 365.25 * 24);
});

test("35 beside 60,000-hour blocks is asked about; ordinary spreads aren't", () => {
  const r = meanLooksLikeRate("35", [105192, 60000], "hours");
  assert.equal(r.use, "35 per million hours");
  assert.equal(r.text, "35 hours is over 1,000 times shorter than any other block here. If it's a failure rate, 35 per million hours = a mean life of 28,571 hours.");
  assert.equal(meanLooksLikeRate("350", [105192, 60000], "hours"), null);
  assert.equal(meanLooksLikeRate("35", [], "hours"), null);
  assert.equal(meanLooksLikeRate("35", [60000], "days"), null);
  assert.equal(meanLooksLikeRate("35 per million hours", [60000], "hours"), null);
  // 5e-4, as a failure rate is written: per hour, never per million hours, and on the first block too.
  for (const others of [[], [10000]]) {
    const small = meanLooksLikeRate("5e-4", others, "hours");
    assert.equal(small.use, "5e-4 per hour");
    assert.equal(small.text, "A mean life of 0.0005 hours is very short. If it's a failure rate, 5e-4 per hour = a mean life of 2,000 hours.");
  }
  assert.equal(meanLooksLikeRate("0.0001", [], "Cycles").use, "0.0001 per cycle");
  assert.equal(readEntry("0.0001 per cycle", "Cycles", "mean").value, 10000);
  assert.equal(meanLooksLikeRate("0.5", [], "hours"), null);
  assert.equal(meanLooksLikeRate("5e-4", [], ""), null);
  assert.equal(typicalLife({ source: "params", distribution_id: "exponential", params: [{ name: "failure_rate", value: 0.001 }] }), 1000);
  assert.equal(typicalLife({ source: "params", distribution_id: "weibull", params: [{ name: "alpha", value: 900 }, { name: "beta", value: 1.4 }] }), 900);
  assert.equal(typicalLife({ source: "saved", modelId: "x" }), null);
});

test("the picker holds the block while a newly picked saved model loads, and has no number boxes", async () => {
  const { readFileSync } = await import("node:fs");
  const src = readFileSync(new URL("./components/ModelPicker.jsx", import.meta.url), "utf8");
  // NEW-J10: the dialog kept the previous model until the new one loaded, and Save saved it.
  const pick = src.slice(src.indexOf("const onPickSaved = async"));
  const firstAwait = pick.indexOf("await ");
  assert.ok(pick.indexOf("onChange(null);") > 0 && pick.indexOf("onChange(null);") < firstAwait);
  // NEW-J22: number boxes let a half-typed "12e" stand while the model kept the last number.
  assert.doesNotMatch(src, /type="number"/);
});

test("a small failure rate under the mean reads as a datasheet gives it, never 2e-5", () => {
  assert.equal(smallRateText({ name: "failure_rate", value: 2e-5 }, "Hours"), "Failure rate λ 20 per million hours");
  assert.equal(smallRateText({ name: "failure_rate", value: 0.5 }, "Hours"), null); // its own label says it
  assert.equal(smallRateText({ name: "beta", value: 0.01 }, "Hours"), null);
});

test("a new block starts on the form the diagram's last one used", () => {
  const block = (id, model, type = "component") => ({ id, type, data: model ? { model } : {} });
  const shot = { kind: "per_demand", source: "params", reliability: 0.95 };
  const weibull = { source: "params", distribution_id: "weibull", params: [{ name: "alpha", value: 100 }, { name: "beta", value: 2 }] };
  const mean = { source: "params", distribution_id: "exponential", params: [{ name: "failure_rate", value: 0.001 }] };
  assert.equal(sourceLikeOthers([block("a", shot), block("b")], "b", "mean"), "oneshot");
  assert.equal(sourceLikeOthers([block("a", shot), block("b", weibull), block("c")], "c", "mean"), "params");
  assert.equal(sourceLikeOthers([block("a", mean), block("b")], "b", "mean"), "mean");
  // Its own model, or nothing to go by: as before.
  assert.equal(sourceLikeOthers([block("a", shot), block("b", weibull)], "b", "mean"), null);
  assert.equal(sourceLikeOthers([block("b")], "b", "mean"), null);
});

test("a half-typed distribution names its blank box; an untouched one says nothing", () => {
  const mean = { label: "Mean repair time, MTTR", value: 48 };
  const spread = { label: "Spread σ (log-std)", value: null };
  assert.equal(stillToEnter([mean, spread]), "Spread σ (log-std)");
  assert.equal(stillToEnter([{ ...mean, value: null }, spread]), null);
  assert.equal(stillToEnter([mean, { ...spread, value: 1 }]), null);
});

test("a lognormal's log-mean from the median people have, and back", () => {
  assert.equal(logMeanOf("24", "Hours"), "3.1780538");
  assert.equal(logMeanOf("1 day", "Hours"), "3.1780538");
  assert.equal(logMeanOf("", "Hours"), "");
  assert.equal(logMeanOf("0", "Hours"), "");
  assert.equal(logMeanOf("soon", "Hours"), "");
  assert.equal(medianOf(3.1780538), "24");
  assert.equal(medianOf(null), "");
});

test("a rate's own words carry its unit, for a form whose unit box is empty", () => {
  for (const t of ["40 per million hours", "40 per million", "412 FIT", "0.00004 per hour"]) assert.equal(unitFromWords(t), "Hours", t);
  assert.equal(unitFromWords("0.002 per cycle"), "Cycles");
  assert.equal(unitFromWords("12 years", "mean"), "Years");
  assert.equal(unitFromWords("12 years"), null); // a rate isn't a time
  for (const t of ["", "40", "40 per", "40 per c", "40 per widget"]) assert.equal(unitFromWords(t), null, t);
});
