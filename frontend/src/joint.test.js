import { test } from "node:test";
import assert from "node:assert/strict";
import {
  covariateParts, fittedPastAge, fleetAnswer, rankColumn, guessLifetimeColumns, lifeLeftNumber, riskText, sortRiskRows, guessReadingColumns, jointBlockLine, jointBlockModel, medianText,
  paramGroups, parseReadings, positionFacts, positionRisk, medianLowerText, readingsText, riskBoundNote, riskTone, riskUpperText, sortColumn, elapsedWords, fitTimeWords, riskCsvRows,
} from "./joint.js";

const col = (name, dtype = "float64", values = null) => ({ name, dtype, values });

test("lifetimes: id, age, flag and the covariates left over", () => {
  const g = guessLifetimeColumns([
    col("pump", "object"), col("hours"), col("failed", "int64", { 0: 10, 1: 30 }), col("load"),
  ]);
  assert.equal(g.id, "pump");
  assert.equal(g.x, "hours");
  assert.equal(g.c, "failed");
  assert.equal(g.invert, true); // "failed" is 1 = failed
  assert.deepEqual(g.covariates, ["load"]);
});

test("readings: id, age and value", () => {
  const g = guessReadingColumns([col("unit_id", "object"), col("age"), col("vibration")]);
  assert.deepEqual(g, { id: "unit_id", age: "age", value: "vibration" });
  const h = guessReadingColumns([col("serial", "object"), col("hours"), col("mm")]);
  assert.deepEqual(h, { id: "serial", age: "hours", value: "mm" });
});

test("covariate parts: both by default, else each list", () => {
  assert.deepEqual(covariateParts([{ name: "a", risk: true, path: true }]), { covariates: ["a"] });
  assert.deepEqual(
    covariateParts([{ name: "a", risk: true, path: false }, { name: "b", risk: true, path: true },
      { name: "c", risk: false, path: false }]),
    { covariates: ["a", "b"], hazard_covariates: ["a", "b"], path_covariates: ["b"] },
  );
});

test("typed readings parse, sort and refuse nonsense", () => {
  assert.deepEqual(parseReadings("40 3.1\n0: 2\n20, 2.5").readings, [[0, 2], [20, 2.5], [40, 3.1]]);
  assert.match(parseReadings("40").error, /age and a value/);
  assert.match(parseReadings("-1 2").error, /since new/);
  assert.equal(readingsText([[0, 2], [40, 3.1]]), "0 2\n40 3.1");
});

test("median remaining life: never infinite", () => {
  assert.equal(medianText({ median_reached: false, median_remaining: null }), "not reached");
  assert.equal(medianText({ median_reached: true, median_remaining: 23.4 }, "Days"), "23.4 days");
  // One precision down a column: not "9.99 days" beside "12 days".
  assert.equal(medianText({ median_remaining: 9.9944 }, "Days"), "10.0 days");
  assert.equal(medianText({ median_remaining: 11.96 }, "Days"), "12.0 days");
  assert.equal(lifeLeftNumber(1234.5), "1,230");
  assert.equal(riskTone(0.6), "danger");
  assert.equal(riskTone(0.2), "warning");
  assert.equal(riskTone(0.01), "success");
});

test("a position's median life left carries its 90% one-sided lower bound; bands name their level", async () => {
  const { bandLevel } = await import("./joint.js");
  const row = { median_reached: true, median_remaining: 531, median_lower: 402.4, life_level: 0.9 };
  assert.equal(medianText(row, "Days"), "531 days (at least 402 days, 90%)");
  // A bound that couldn't be worked out says so, never a blank.
  assert.equal(medianText({ ...row, median_lower: null }, "Days"), "531 days (no 90% bound here)");
  // Not reached: no bound either way.
  assert.equal(medianText({ ...row, median_reached: false, median_remaining: null }, "Days"), "not reached");
  // A row without a life level (the model page's own units): as before.
  assert.equal(medianText({ median_reached: true, median_remaining: 531 }, "Days"), "531 days");
  assert.equal(bandLevel(0.1), "90%");
  assert.equal(bandLevel(0.05), "95%");
  assert.equal(bandLevel(undefined), "95%");
});

test("block model and line", () => {
  const m = jointBlockModel({ id: "m1", name: "Pumps", unit: "Days" }, { id: "P3" });
  assert.equal(m.kind, "joint");
  assert.equal(m.unit, "Days"); // the time unit, as every block model's
  assert.deepEqual(m.joint_unit, { id: "P3" });
  assert.equal(jointBlockLine(m), "Condition and life · unit P3");
  assert.equal(jointBlockLine({ joint_unit: { age: 50, markers: [[0, 1]] } }, "d"), "Condition and life · age 50 d, 1 reading");
});

test("parameters grouped by part", () => {
  const g = paramGroups([
    { part: "path", part_label: "Reading path", name: "a" },
    { part: "path", part_label: "Reading path", name: "b" },
    { part: "link", part_label: "Link", name: "marker_effect" },
  ]);
  assert.deepEqual(g.map((x) => [x.label, x.rows.length]), [["Reading path", 2], ["Link", 1]]);
});

test("a chance of failing is never shown as certain", () => {
  assert.equal(riskText(1), "> 99.9%");
  assert.equal(riskText(0.9996), "> 99.9%");
  assert.equal(riskText(0.9958), "99.5%");
  assert.equal(riskText(0.6375), "64%");
  assert.equal(riskText(0.0004), "< 0.1%");
  assert.equal(riskText(0), "< 0.1%");
  assert.equal(riskText(null), "—");
});

test("the risk table is sorted by the named column, ties by median life left", () => {
  // The review's rows: P38 sat above P8 with both showing "99%" for 90 days
  // and P8 higher at 30. Now the 90-day column shows the difference.
  const rows = [
    { id: "P35", risk: [0.8715, 1, 1], median_remaining: 11.96 },
    { id: "P38", risk: [0.6302, 0.9942, 1], median_remaining: 22.4 },
    { id: "P6", risk: [0.9178, 1, 1], median_remaining: 9.99 },
    { id: "P8", risk: [0.6375, 0.9915, 1], median_remaining: 21.8 },
    { id: "P1", risk: [0.1, 0.3, 0.6], median_reached: false, median_remaining: null },
  ];
  assert.deepEqual(sortRiskRows(rows).map((r) => r.id), ["P6", "P35", "P38", "P8", "P1"]);
  assert.deepEqual(rows.map((r) => riskText(r.risk[1])).slice(0, 4), ["> 99.9%", "99.4%", "> 99.9%", "99.1%"]);
  // Shown alike: the shorter median life left first.
  const tied = [{ id: "a", risk: [0, 0.5], median_remaining: 30 }, { id: "b", risk: [0, 0.5], median_remaining: 20 }];
  assert.deepEqual(sortRiskRows(tied).map((r) => r.id), ["b", "a"]);
  assert.deepEqual(sortRiskRows(rows, 0).map((r) => r.id), ["P6", "P35", "P8", "P38", "P1"]);
});

test("a class's fleet in one line: how many positions, how many with risk now, and the highest", () => {
  const horizons = { labels: ["30 days", "90 days", "365 days"], values: [30, 90, 365] };
  const pump = (name, risk) => ({ position: { name }, scored: !!risk, risk });
  assert.equal(sortColumn(horizons.labels), 1);
  assert.equal(sortColumn(["30 days"]), 0);
  assert.equal(fleetAnswer(null), "");
  assert.equal(
    fleetAnswer({ positions: 2, scored: 2, horizons, members: [pump("Pump 1", [0.28, 0.65, 0.997]), pump("Pump 4", [0.11, 0.32, 0.9])] }),
    "2 positions · all with risk now · highest: Pump 1, 65% in the next 90 days",
  );
  // Members that can't be scored come after: the count says how many can, and the first scored one is the highest.
  assert.equal(
    fleetAnswer({ positions: 1200, scored: 1, horizons, members: [pump("", [0.0004, 0.9995, 1]), pump("Spare", null)] }),
    "1,200 positions · 1 with risk now · highest: (no name), > 99.9% in the next 90 days",
  );
  assert.equal(fleetAnswer({ positions: 1, scored: 0, horizons, members: [pump("Valve", null)] }), "1 position · no risk now yet");
});

test("a class's fleet answer line: its positions, how many with risk now and the highest", () => {
  // The fleet as the server reads it (for one asset, ?within=: only that asset's members, counted there).
  const horizons = { labels: ["30 days", "90 days", "1 year"] };
  const member = (id, name, risk) => ({ position: { id, name }, scored: !!risk, risk });
  const b = { horizons, positions: 2, scored: 2,
    members: [member("b1", "Station B pump 1", [0.2, 0.5, 0.9]), member("b2", "Station B pump 2", [0.1, 0.3, 0.8])] };
  assert.equal(fleetAnswer(b), "2 positions · all with risk now · highest: Station B pump 1, 50% in the next 90 days");
  const a = { horizons, positions: 2, scored: 1,
    members: [member("a1", "Station A pump 1", [0.3, 0.7, 0.99]), member("a2", "Station A pump 2", null)] };
  assert.equal(fleetAnswer(a), "2 positions · 1 with risk now · highest: Station A pump 1, 70% in the next 90 days");
  assert.equal(fleetAnswer({ horizons, positions: 1, scored: 0, members: [member("a2", "A", null)] }), "1 position · no risk now yet");
  assert.equal(fleetAnswer(null), "");
});

test("one position's risk now: its summary and charts, or why there are none, in words", () => {
  const model = { id: "m1", name: "Feed pumps", path: "/models/joint/m1", unit: "Days" };
  const member = (over = {}) => ({
    position: { id: "p1", name: "Pump 1" }, item: { id: "i1", name: "Unit 7", serial: "S-7" }, age: 120, model: { id: "m1", name: "Feed pumps" },
    point: { id: "pt", name: "Vibration", unit: "mm/s", on: "position" }, last_reading: { on: "2026-11-01", value: 4.23456, unit: "mm/s" },
    n_readings: 12, scored: false, why: null, ...over,
  });
  assert.equal(positionRisk(null), null);
  // Scored, with its curves: the summary and the charts.
  const scored = member({ scored: true, risk: [0.1, 0.3, 0.8], unit: { unit_id: "Pump 1", age: 120, markers: [], prediction: {} } });
  assert.deepEqual(positionRisk({ member: scored, model, age_unit: "Days" }), { state: "scored", why: null, facts: null });
  // No model linked: no reason from the read (the tab says how to link one), and what is known all the same.
  const none = positionRisk({ member: member({ model: null }), model: null, age_unit: "Days" });
  assert.equal(none.state, "no-model");
  assert.equal(none.why, null);
  assert.equal(none.facts, "Fitted here: Unit 7 (S-7), age 120 days. Last reading of Vibration: 4.23 mm/s on 2026-11-01.");
  // A model that can't score it yet: the read's own reason.
  const why = "No vibration readings since this item went into service (2026-07-01). Record one on “Vibration”.";
  const not = positionRisk({ member: member({ why, last_reading: null, n_readings: 0 }), model, age_unit: "Days" });
  assert.equal(not.state, "not-scored");
  assert.equal(not.why, why);
  assert.equal(not.facts, "Fitted here: Unit 7 (S-7), age 120 days. No readings of Vibration since this item went in.");
  // Scored in the table but read without its curves, or with no reason given: still words, never a blank.
  const bare = positionRisk({ member: member({ scored: true }), model, age_unit: "Days" });
  assert.equal(bare.state, "not-scored");
  assert.match(bare.why, /^The model gave no risk for this position/);
  // Nothing fitted: the read says so, with or without a model; no facts.
  const empty = "No item is fitted here, so there is no age or readings to work a risk out from. Fit an item to see its risk.";
  assert.deepEqual(positionRisk({ member: null, model: null, why: empty }), { state: "no-model", why: empty, facts: null });
  assert.deepEqual(positionRisk({ member: null, model, why: empty }), { state: "not-scored", why: empty, facts: null });
});

test("a member's facts: numbers to three figures with their units, never NaN", () => {
  assert.equal(positionFacts(null), null);
  assert.equal(positionFacts({ item: { name: "", serial: "" }, age: 1 }, "Days"), "Fitted here: (no name), age 1 day.");
  assert.equal(
    positionFacts({ item: { name: "Unit" }, age: 12345.678, point: { name: "Wear" }, last_reading: { on: "2026-10-30", value: 0.000123456, unit: "" } }),
    "Fitted here: Unit, age 12,300 days. Last reading of Wear: 1.23e-4 on 2026-10-30.",
  );
  const odd = positionFacts({ item: { name: "Unit" }, age: NaN, last_reading: { on: "2026-10-30", value: Infinity, unit: "mm" } });
  assert.ok(!/NaN|Infinity/.test(odd));
});

test("a model links to the Explorer only where a position uses it", async () => {
  const { usedOnPositions } = await import("./joint.js");
  const links = [{ model_type: "model", model_id: "m1" }, { model_type: "rbd", model_id: "m2" }];
  assert.equal(usedOnPositions(links, "m1"), true);
  assert.equal(usedOnPositions(links, "m2"), false); // an RBD link with the same id isn't this model
  assert.equal(usedOnPositions(links, "m3"), false); // fitted from a dataset only
  assert.equal(usedOnPositions(null, "m1"), false);
  assert.equal(usedOnPositions(links, ""), false);
});

test("each chance of failing carries its 90% upper bound, or the table says why not", () => {
  assert.equal(riskUpperText(0.7953), "≤ 80%");
  assert.equal(riskUpperText(null), "");
  assert.equal(riskUpperText(0.99995), "≤ 100%");
  assert.equal(medianLowerText({ median_remaining: 10.9, median_lower: 6.6 }, "Days"), "≥ 6.6 days");
  assert.equal(medianLowerText({ median_remaining: null, median_reached: false, median_lower: 6.6 }), "");
  assert.match(riskBoundNote([{ risk: [0.2, 0.6], risk_upper: [0.3, 0.8] }]), /90% one-sided upper bound/);
  assert.match(riskBoundNote([{ risk: [0.2, 0.6] }]), /^No 90% bounds.*saved before.*Fit a new model/);
  assert.equal(riskBoundNote([]), "");
});

test("a rate-of-change link needs a path whose rate is finite at age 0", async () => {
  const { linkIssue, JOINT_LINKS, jointLinkWords } = await import("./joint.js");
  assert.deepEqual(JOINT_LINKS.map((l) => l.value), ["value", "slope", "value_slope", "cumulative"]);
  assert.equal(linkIssue("cumulative", "logarithmic"), null); // the area is finite from new on every path
  assert.equal(linkIssue("value", "logarithmic"), null);
  assert.equal(linkIssue("slope", "linear"), null);
  assert.equal(linkIssue("value_slope", "quadratic"), null);
  assert.match(linkIssue("slope", "logarithmic"), /linear, exponential or quadratic/);
  assert.match(linkIssue("value_slope", "power", ["linear"]), /linear/);
  assert.equal(jointLinkWords(undefined), "the reading's current value");
  assert.match(jointLinkWords("slope"), /how fast/);
});

test("a level to count exposure above goes with the accumulated-exposure link only", async () => {
  const { exposureLevel, exposureUnit, jointLinkWords } = await import("./joint.js");
  assert.deepEqual(exposureLevel("3", "cumulative"), { value: 3, error: null });
  assert.deepEqual(exposureLevel(" ", "cumulative"), { value: null, error: null });
  assert.deepEqual(exposureLevel("3", "value"), { value: null, error: null }); // ignored for other links
  assert.match(exposureLevel("hot", "cumulative").error, /Enter a number/);
  assert.equal(exposureUnit("mm/s", "Days"), "mm/s·day");
  assert.equal(exposureUnit("", ""), "unit·time unit");
  assert.match(jointLinkWords("cumulative"), /accumulated total/);
});

test("the ranking uses the horizon that tells the running units apart, and the words name it", () => {
  // The feed pumps: four show "> 99.9%" over 90 days and one 99.8%, so the 90-day column can't rank
  // them; the 30-day column can, and the headline and the table's words say 30 days.
  const labels = ["30 days", "90 days", "365 days"];
  const pumps = [
    { id: "P-04", risk: [0.73, 0.998, 1], median_remaining: 17.8 },
    { id: "P-19", risk: [0.91, 0.99995, 1], median_remaining: 10.5 },
    { id: "P-20", risk: [0.856, 0.99993, 1], median_remaining: 12.6 },
    { id: "P-32", risk: [0.852, 0.99992, 1], median_remaining: 13.0 },
    { id: "P-33", risk: [0.879, 0.99994, 1], median_remaining: 11.8 },
  ];
  assert.equal(rankColumn(pumps, labels), 0);
  assert.deepEqual(sortRiskRows(pumps, rankColumn(pumps, labels)).map((r) => r.id), ["P-19", "P-33", "P-20", "P-32", "P-04"]);
  // Where the middle horizon separates them as well as any, it stays the one.
  const spread = [{ id: "a", risk: [0.1, 0.5, 0.9] }, { id: "b", risk: [0.2, 0.6, 0.95] }];
  assert.equal(rankColumn(spread, labels), 1);
  assert.equal(rankColumn(spread, ["30 days"]), 0);
  const horizons = { labels };
  const member = (name, risk) => ({ position: { name }, scored: true, risk });
  assert.equal(fleetAnswer({ horizons, positions: 2, scored: 2, members: [member("A", [0.5, 0.9999, 1]), member("B", [0.8, 0.99999, 1])] }),
    "2 positions · all with risk now · highest: B, 80% in the next 30 days");
});

test("condition monitoring below a node in one line: counts and the highest, never a sum", async () => {
  const { belowAnswer } = await import("./joint.js");
  const horizons = { labels: ["30 days", "90 days", "365 days"] };
  const row = (name, risk) => ({ position: { name }, scored: true, risk, median_remaining: 100 });
  assert.equal(belowAnswer(null), "");
  assert.equal(belowAnswer({ positions: 0, scored: 0, horizons, members: [] }), "0 positions with condition monitoring here and below");
  assert.equal(
    belowAnswer({ positions: 3, scored: 2, horizons, members: [row("Pump A1", [0.01, 0.05, 0.4]), row("Pump B1", [0.02, 0.2, 0.9]), { position: { name: "Pump B2" }, scored: false }] }),
    "3 positions with condition monitoring here and below · 2 with risk now · highest: Pump B1, 20% in the next 90 days",
  );
});

test("jointFitSentence: the How it was fitted note, words joined with spaces", async () => {
  const { jointFitSentence } = await import("./joint.js");
  const base = { path_label: "Linear", path_formula: "a + b·t", link: "value", covariates: ["load"] };
  assert.equal(jointFitSentence(base),
    "The reading follows a linear path (a + b·t) for each unit, with the units' paths spread about the mean; "
    + "the failure risk is Weibull, raised or lowered by the reading's current value and the covariates.");
  assert.match(jointFitSentence({ ...base, link: "value_slope" }), /how fast it is changing and the covariates\.$/);
  assert.match(jointFitSentence({ ...base, covariates: [] }), /by the reading's current value\.$/);
  assert.doesNotMatch(jointFitSentence(base), /valueand|\s{2}/);
  assert.match(jointFitSentence({ link: "slope" }), /^The reading follows its path for each unit/);
});

test("a unit entered at an earlier age than the data runs to says what the model was fitted to", () => {
  assert.equal(fittedPastAge({ age: 5000, fitted_to: 12000 }, "Hours"),
    "Fitted to data up to 12,000 hours. For what was known at this age, fit a dataset that stops at it.");
  assert.equal(fittedPastAge({ age: 12000, fitted_to: 12000 }, "Hours"), "");
  assert.equal(fittedPastAge({ age: 5000 }, "Hours"), ""); // a running unit of the model's own, or an older answer
});

test("the running units as CSV: every stretch, each chance and life left with its 90% bound", () => {
  const rows = [
    { id: "GB-60", age: 5000, risk: [0.92, 0.999], risk_upper: [0.996, 1], median_remaining: 221.4, median_lower: 127.2, median_reached: true },
    { id: "GB-15", age: 5000, risk: [0.004, 0.02], median_reached: false, median_remaining: null },
    { id: "GB-99", age: 10 },
  ];
  const out = riskCsvRows(rows, ["720 hours (30 days)", "1,000 hours"], "Hours");
  assert.deepEqual(out[0], ["Unit", "Age (hours)",
    "Chance of failing in the next 720 hours (30 days)", "At most (90% one-sided), next 720 hours (30 days)",
    "Chance of failing in the next 1,000 hours", "At most (90% one-sided), next 1,000 hours",
    "Median life left (hours)", "Median life left, at least (90% one-sided) (hours)"]);
  assert.deepEqual(out[1], ["GB-60", 5000, 0.92, 0.996, 0.999, 1, 221.4, 127.2]);
  assert.deepEqual(out[2], ["GB-15", 5000, 0.004, "", 0.02, "", "not reached", ""]);
  assert.equal(out.length, 3); // one with no risk has nothing to give
});

test("a fit's wait: a range from its readings, and how long it has been", () => {
  assert.equal(fitTimeWords(40), "a few seconds to 20 seconds");
  assert.equal(fitTimeWords(504), "20 seconds to 3 minutes");
  assert.equal(fitTimeWords(6000), "2 minutes to 30 minutes");
  assert.equal(fitTimeWords(undefined), "");
  assert.equal(elapsedWords(7.9), "7 s");
  assert.equal(elapsedWords(125), "2 min 5 s");
});
