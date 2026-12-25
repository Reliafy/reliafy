import { test } from "node:test";
import assert from "node:assert/strict";
import { bodyOf, carryNumbers, dataOptions, effective, previewKey, priorChoices, problem, refusalWords } from "./fitDialog.js";

const base = { data: "position", method: "mle", priorKind: "class", distribution: "weibull", trust: "guide", modes: [], exclude: [],
  unit: "hours", params: {}, b10: {}, shape: {} };

test("the data choice sets what the method and prior can be", () => {
  assert.deepEqual(effective(base), { method: "mle", priorKind: null });
  assert.deepEqual(effective({ ...base, data: "both" }), { method: "bayes", priorKind: "class" });
  assert.deepEqual(effective({ ...base, method: "bayes" }), { method: "bayes", priorKind: "class" });
  // The class as data can't be the prior too.
  assert.deepEqual(effective({ ...base, data: "class", method: "bayes", priorKind: "class" }), { method: "bayes", priorKind: "model" });
  assert.deepEqual(priorChoices("class").map((p) => p.value), ["model", "library", "params", "around", "b10"]);
  assert.deepEqual(priorChoices("position").map((p) => p.value), ["class", "model", "library", "params", "around", "b10"]);
});

test("the request for each choice, and what's missing", () => {
  assert.deepEqual(bodyOf(base), { data: "position", method: "mle", distribution: "weibull", failure_mode_ids: [], exclude: [] });
  assert.deepEqual(bodyOf({ ...base, data: "both" }).prior, { kind: "class" });
  assert.equal(bodyOf({ ...base, data: "both" }).trust, "guide");
  const nums = { ...base, method: "bayes", priorKind: "params", params: { alpha: "400", beta: "3" } };
  assert.equal(problem({ ...nums, params: {} }), "Give the prior's numbers.");
  assert.equal(problem(nums), null);
  assert.deepEqual(bodyOf(nums).prior, { kind: "params", distribution: "weibull", unit: "hours",
    params: [{ name: "alpha", value: 400 }, { name: "beta", value: 3 }] });
  assert.equal(problem({ ...base, method: "bayes", priorKind: "model" }), "Pick the model to use as the prior.");
  assert.equal(problem({ ...base, method: "bayes", distribution: "best" }), "“Best of” is for a plain fit: choose a distribution.");
  assert.notEqual(previewKey(base), previewKey({ ...base, data: "class" }));
});

test("the panel's words: For, the history, a refusal's way out", async () => {
  const { countsWords, forWords, historyRow, refusalSwitch } = await import("./fitDialog.js");
  const modes = Array.from({ length: 8 }, (_, i) => ({ id: `m${i}`, text: `Mode ${i}` }));
  assert.equal(forWords(modes, []), "All failures of this position");
  assert.equal(forWords(modes, ["m2"]), "Mode 2");
  assert.equal(forWords(modes, ["m1", "m2", "m3"]), "3 of 8 picked");
  assert.equal(countsWords({ failures: 0, suspensions: 1 }), "0 failures, 1 suspension");
  assert.deepEqual(historyRow({ c: 0, x: 1440.4, to: "2026-01-02", failure_mode: "Seal leaks", item: "P1" }, "Days"),
    { none: false, when: "2026-01-02", what: "Seal leaks · P1", age: "1,440 days", kind: "Failure" });
  // Fitted today: it has no life yet, so the fit doesn't count it, and the row says so.
  const today = historyRow({ c: 1, x: 0, from: "2026-11-13", status: "still fitted" }, "days");
  assert.deepEqual([today.none, today.age, today.kind], [true, "0 days", "Not counted yet"]);
  assert.equal(historyRow({ c: 1, x: 90, from: "2026-03-01", status: "still fitted" }).what, "Still running");
  assert.equal(historyRow({ c: 2, xl: 100, xr: 200 }, "days").age, "100–200 days");
  assert.deepEqual(refusalSwitch("mle"), { to: "bayes", label: "Fit with a prior instead" });
  assert.equal(refusalSwitch("bayes"), null);
});

test("Data and Prior as dropdowns, and a prior around a value between two bounds", async () => {
  const { AROUND_PARAMS, aroundParams, dataOptions, showsTrust, PRIOR_CHOICES } = await import("./fitDialog.js");
  assert.deepEqual(dataOptions({ positionCounts: { failures: 0, suspensions: 1 }, cls: { positions: 2, failures: 5, suspensions: 2 } }).map((o) => o.label), [
    "This position's history (0 failures, 1 suspension)", "The class's pooled history (2 positions, 5 failures, 2 suspensions)",
    "Both: this position's, with the class's as a prior"]);
  assert.deepEqual(dataOptions({ hasClass: false }).map((o) => o.value), ["position"]);
  assert.deepEqual(PRIOR_CHOICES.map((p) => p.value), ["class", "model", "library", "params", "around", "b10"]);
  assert.ok(showsTrust("params") && !showsTrust("around") && !showsTrust("b10"));
  assert.deepEqual(AROUND_PARAMS.weibull.map(([n]) => n), ["alpha", "beta"]);
  const s = { ...base, method: "bayes", priorKind: "around", around: { alpha: { about: "4", lo: "3", hi: "6" }, beta: { lo: "1.5", hi: "3" } } };
  assert.deepEqual(aroundParams(s).params, { alpha: { about: 4, between: [3, 6] }, beta: { between: [1.5, 3] } });
  assert.equal(problem(s), null);
  assert.deepEqual(bodyOf(s).prior, { kind: "around", distribution: "weibull", unit: "hours",
    params: { alpha: { about: 4, between: [3, 6] }, beta: { between: [1.5, 3] } } });
  assert.match(problem({ ...s, around: { alpha: { lo: "6", hi: "3" } } }), /low bound must be below/);
  assert.match(problem({ ...s, around: { alpha: { about: "9", lo: "3", hi: "6" } } }), /must lie between/);
  assert.match(problem({ ...s, around: { alpha: { lo: "3" } } }), /both bounds/);
  assert.match(problem({ ...s, around: {} }), /at least one/);
  const e = { ...s, distribution: "exponential", around: { mean: { lo: "100", hi: "300" }, failure_rate: { lo: "0.001", hi: "0.01" } } };
  assert.match(problem(e), /not both/);
});

test("a prior around a value with a spread on the log scale: the 90% range it means", async () => {
  const { aroundParams, spreadBounds } = await import("./fitDialog.js");
  const [lo, hi] = spreadBounds("alpha", "45000", "0.3");
  assert.ok(Math.abs(lo - 27473.6) < 1 && Math.abs(hi - 73707) < 2, `${lo} ${hi}`);
  // mu is a log already: its range is either side of it, and it can be below 0.
  assert.deepEqual(spreadBounds("mu", "-2", "0.5").map((v) => Math.round(v * 1000) / 1000), [-2.822, -1.178]);
  for (const [about, spread] of [["", "0.3"], ["45000", ""], ["45000", "0"], ["-1", "0.3"], ["x", "0.3"]]) {
    assert.equal(spreadBounds("alpha", about, spread), null);
  }
  const s = { ...base, method: "bayes", priorKind: "around", aroundBy: "spread",
    around: { alpha: { about: "45000", spread: "0.3" }, beta: { about: "2.2", spread: "0.2" } } };
  assert.equal(problem(s), null);
  assert.deepEqual(aroundParams(s).params.alpha, { about: 45000, between: [lo, hi] });
  assert.match(problem({ ...s, around: { alpha: { about: "45000" } } }), /its value and a spread above 0/);
  // Bounds typed before are kept, and not sent, while the spread is asked for.
  assert.match(problem({ ...s, around: { alpha: { lo: "1", hi: "2" } } }), /at least one/);
});

test("numbers typed under one kind of prior are there under the other that takes them", () => {
  const s = { ...base, distribution: "weibull", params: { alpha: "45000", beta: "2.2" }, around: {} };
  assert.deepEqual(carryNumbers(s, "around"), { around: { alpha: { about: "45000" }, beta: { about: "2.2" } } });
  // What's already typed there stays, with its spread.
  assert.deepEqual(carryNumbers({ ...s, around: { alpha: { about: "40000", spread: "0.3" }, beta: { spread: "0.2" } } }, "around"),
    { around: { alpha: { about: "40000", spread: "0.3" }, beta: { spread: "0.2", about: "2.2" } } });
  assert.deepEqual(carryNumbers({ ...s, params: {}, around: { alpha: { about: "45000", spread: "0.3" } } }, "params"), { params: { alpha: "45000" } });
  assert.deepEqual(carryNumbers(s, "library"), {});
  assert.deepEqual(carryNumbers({ ...s, params: {} }, "around"), {});
});

test("a library record as the prior", async () => {
  const { libraryPriorWords, showsTrust } = await import("./fitDialog.js");
  const s = { ...base, method: "bayes", priorKind: "library", distribution: "exponential" };
  assert.equal(problem(s), "Pick a library record.");
  assert.deepEqual(bodyOf({ ...s, recordId: "nrc-inl-2020:aov-fc" }).prior, { kind: "library", record_id: "nrc-inl-2020:aov-fc" });
  const w = { ...s, recordId: "r1", distribution: "weibull", libShape: { lo: "0.8", hi: "3" } };
  assert.deepEqual(bodyOf(w).prior, { kind: "library", record_id: "r1", shape: [0.8, 3] });
  assert.match(problem({ ...w, libShape: { lo: "3", hi: "1" } }), /low < high/);
  assert.ok(!showsTrust("library"));
  assert.match(libraryPriorWords("exponential"), /conjugate/);
  assert.match(libraryPriorWords("weibull"), /prior on the mean life/);
  // A rate record says the life it implies, so its scale can be checked; a per-demand one what it needs.
  const rate = { kind: "rate", mean: 3.47e-8, units: "per hour (calendar)", distribution: "gamma(alpha=0.798, beta=23000000.0)" };
  assert.match(libraryPriorWords("exponential", rate), /3\.47e-8 per hour \(calendar\), is a mean life of about 2\.88e7 hours \(3,290 years\)/);
  assert.match(libraryPriorWords("exponential", rate), /conjugate/);
  const demand = { kind: "per_demand", mean: 3.43e-4, units: "per demand", distribution: "beta(alpha=2.48, beta=7220.0)" };
  assert.match(libraryPriorWords("weibull", demand), /demands a year/);
  assert.doesNotMatch(libraryPriorWords("exponential", demand), /conjugate/);
});

test("refusalWords names the distribution as the app does; dataOptions counts positions in the singular", () => {
  assert.equal(refusalWords("This position's history has 0 failures; a plain weibull fit needs at least 2. Or fit with a prior."),
    "This position's history has 0 failures; a plain Weibull fit needs at least 2. Or fit with a prior.");
  assert.equal(refusalWords("a lognormal model needs at least 2"), "a Lognormal model needs at least 2");
  assert.equal(refusalWords(null), "");
  const opts = dataOptions({ cls: { positions: 1, failures: 0, suspensions: 1 } });
  assert.match(opts[1].label, /\(1 position, /);
});

test("the fit opens as its opener asked, and counts as changed only when a choice is", async () => {
  const { fitChanged, fitTitle, initialFit } = await import("./fitDialog.js");
  const plain = initialFit();
  assert.equal(plain.data, "position");
  assert.equal(plain.method, "mle");
  assert.equal(plain.distribution, "weibull");
  // A library record as the prior opens on the exponential (the exact update).
  const lib = initialFit({ method: "bayes", priorKind: "library", recordId: "r1" });
  assert.equal(lib.distribution, "exponential");
  assert.equal(lib.recordId, "r1");
  // A refit keeps the row's failure modes.
  assert.deepEqual(initialFit({}, { failure_modes: [{ id: "m1" }, { id: "m2" }] }).modes, ["m1", "m2"]);

  assert.equal(fitChanged(plain, initialFit()), false);
  assert.equal(fitChanged(plain, { ...plain, method: "bayes" }), true);
  assert.equal(fitChanged(plain, { ...plain, exclude: new Set(["f1"]) }), true);
  assert.equal(fitChanged(plain, { ...plain, params: { alpha: "400" } }), true);
  // Typed and cleared again, or only asked about an age: nothing to lose.
  assert.equal(fitChanged(plain, { ...plain, params: { alpha: "" } }), false);
  assert.equal(fitChanged(plain, { ...plain, around: { alpha: { about: "", lo: "" } } }), false);
  assert.equal(fitChanged(plain, { ...plain, age: "1000" }), false);
  // The same failure modes picked in another order are the same.
  assert.equal(fitChanged({ ...plain, modes: ["a", "b"] }, { ...plain, modes: ["b", "a"] }), false);

  assert.equal(fitTitle(), "Fit a life model");
  assert.equal(fitTitle({ id: "l1" }), "Refit the life model");
});

test("a model row as the prior: an earlier update is updated in place, any other starts a new fit", async () => {
  const { bodyOf: body, fitTitle, initialFit, keepsOwnPrior, priorFrom } = await import("./fitDialog.js");
  const update = { id: "l1", role: "bayesian", model_id: "m1", failure_modes: [{ id: "fm1" }] };
  const plain = { id: "l2", role: "fitted", model_id: "m2" };
  assert.deepEqual(priorFrom(update), { start: { method: "bayes", priorKind: "model", modelId: "m1", update: true }, link: update });
  assert.deepEqual(priorFrom(plain), { start: { method: "bayes", priorKind: "model", modelId: "m2" }, link: null });
  assert.equal(fitTitle(update, priorFrom(update).start), "Update with new failures");
  assert.equal(fitTitle(null, priorFrom(plain).start), "Fit a life model");
  // The form opens with the row's model as the prior, its failure modes kept; the request names it.
  const s = initialFit(priorFrom(update).start, update);
  assert.deepEqual(s.modes, ["fm1"]);
  assert.deepEqual(body(s).prior, { kind: "model", model_id: "m1" });
  assert.equal(body(s).method, "bayes");
  // Trust isn't asked of an update's own prior: the preview says so, and before it answers, the row it opened on.
  assert.ok(keepsOwnPrior(s, priorFrom(update).start));
  assert.ok(!keepsOwnPrior({ ...s, modelId: "m9" }, priorFrom(update).start));
  assert.ok(!keepsOwnPrior({ ...s, priorKind: "params" }, priorFrom(update).start));
  assert.ok(!keepsOwnPrior(initialFit(priorFrom(plain).start), priorFrom(plain).start));
  assert.ok(keepsOwnPrior(s, {}, { trust: { id: "kept" } }));
  assert.ok(!keepsOwnPrior(s, priorFrom(update).start, { trust: { id: "guide" } }));
});

test("the fit pane's preset: the opener's, else the address's row once the rows are read", async () => {
  const { fitPreset } = await import("./fitDialog.js");
  const rows = [{ id: "l1", role: "bayesian", model_id: "m1" }, { id: "l2", role: "fitted", model_id: "m2" }];
  const seed = { start: { data: "class" }, link: { id: "l3" } };
  assert.deepEqual(fitPreset(seed, "l1", rows), { start: { data: "class" }, link: { id: "l3" } });
  assert.deepEqual(fitPreset(null, null, null), { start: {}, link: null });
  // A reload of ?fit=p1&prior=l1: waits for the rows, then opens as the menu did.
  assert.equal(fitPreset(null, "l1", null), null);
  assert.deepEqual(fitPreset(null, "l1", rows), { start: { method: "bayes", priorKind: "model", modelId: "m1", update: true }, link: rows[0] });
  assert.deepEqual(fitPreset(null, "l2", rows).link, null);
  // A row that's gone (unlinked since): a plain fit.
  assert.deepEqual(fitPreset(null, "gone", rows), { start: {}, link: null });
});

test("savesForClass: a plain fit of the class's pooled history, one distribution, nothing left out", async () => {
  const { savesForClass } = await import("./fitDialog.js");
  const s = { data: "class", method: "mle", distribution: "weibull", exclude: new Set() };
  assert.equal(savesForClass(s, "Seal"), true);
  assert.equal(savesForClass(s, ""), false);
  assert.equal(savesForClass({ ...s, data: "position" }, "Seal"), false);
  assert.equal(savesForClass({ ...s, method: "bayes" }, "Seal"), false);
  assert.equal(savesForClass({ ...s, distribution: "best" }, "Seal"), false);
  assert.equal(savesForClass({ ...s, exclude: new Set(["f1"]) }, "Seal"), false);
});
