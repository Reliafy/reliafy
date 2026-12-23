import { test } from "node:test";
import assert from "node:assert/strict";
import { answerAtTime, boundsStatement, formatProbability, formatReliability, oneIn, timeInWords, importanceHeading, importanceOrder, importanceOutOfDate, mostToGain, publicEvalTime, publicRbdAnswer, rbdKeyFigures, reliabilityMethod, reliabilityPct, setsInShort } from "./rbdCalcText.js";

test("a reliability near 1 keeps the digits that show its gap to 1", () => {
  assert.equal(formatReliability(0.99994), "0.99994");
  assert.equal(formatReliability(0.999871234), "0.99987");
  assert.equal(formatReliability(0.904612), "0.9046");
  assert.equal(formatReliability(0.5), "0.5");
  assert.equal(formatReliability(1), "1");
  assert.equal(formatReliability(0.9999999999999999), "1");
  assert.equal(formatReliability(0), "0");
  assert.equal(formatReliability(null), "—");
});

test("a failure probability: scientific when small, a percentage from 1%", () => {
  assert.equal(formatProbability(6.0e-5), "6.0 × 10⁻⁵");
  assert.equal(formatProbability(0.00123), "1.2 × 10⁻³");
  assert.equal(formatProbability(0.103), "10%");
  assert.equal(oneIn(6.0e-5), "16,700");
  assert.equal(oneIn(0.004), "250");
  assert.equal(oneIn(0.103), null);
  assert.equal(oneIn(0.6), null);
});

test("times in words", () => {
  assert.equal(timeInWords(1, "Hours"), "1 hour");
  assert.equal(timeInWords(8760, "Hours"), "8,760 hours");
  assert.equal(timeInWords(3, ""), "3");
});

test("the answer at the time asked about", () => {
  assert.deepEqual(answerAtTime({ r: 0.99994, t: 1, unit: "Hours" }), {
    over: "the first 1 hour",
    reliability: "0.99994",
    failure: "Failure probability 6.0 × 10⁻⁵ (1 in 16,700).",
  });
  assert.equal(answerAtTime({ r: 0.9, t: 100, unit: "Hours", now: true }).over, "the next 100 hours");
  assert.equal(answerAtTime({ r: 0.9, t: 100, unit: "Hours", survived: 500 }).over,
    "a further 100 hours, having survived 500 hours (ages 500 → 600 hours)");
  assert.equal(answerAtTime({ r: 0.3, t: 100, unit: "Hours" }).failure, "Failure probability 70%.");
  assert.equal(answerAtTime({ r: null, t: 1 }), null);
  assert.equal(answerAtTime({ r: 0.9, t: "" }), null);
});

test("a life's band reads as its one-sided lower bound, in the design system's two forms", async () => {
  const { lifeBoundText, lifeBoundSentence, lifeBoundOf } = await import("./rbdCalcText.js");
  assert.equal(lifeBoundText({ lower: 915.7, upper: 1690, bound: 1012.3 }, 0.9), "≥ 1,012 · 90% one-sided");
  assert.equal(lifeBoundText({ lower: 1664, upper: 3297, bound: 1880.48 }, 0.9, "Hours"), "≥ 1,880 hours · 90% one-sided");
  assert.equal(lifeBoundSentence({ lower: 1664, upper: 3297, bound: 1880.48 }, 0.9, "Hours"), "(at least 1,880 hours, 90% one-sided)");
  // A result from before the rule: the two-sided lower end, at its own one-sided level.
  assert.equal(lifeBoundText({ lower: 915.7, upper: 1690 }, 0.9), "≥ 915.7 · 95% one-sided");
  assert.deepEqual(lifeBoundOf({ lower: 915.7, upper: 1690 }, 0.9), { value: 915.7, level: 0.95 });
  assert.equal(lifeBoundText(null, 0.9), null);
  assert.equal(lifeBoundSentence({ lower: null, upper: null }, 0.9), null);
  assert.equal(lifeBoundText({ lower: null, upper: null }, 0.9), null);
  // Never "at 90%" (the design system's rule).
  assert.doesNotMatch(lifeBoundText({ bound: 10 }, 0.9), / at /);
});

test("a reliability's bound and interval in the row form", async () => {
  const { reliabilityBoundText, reliabilityIntervalText } = await import("./rbdCalcText.js");
  assert.equal(reliabilityBoundText(0.89219, 0.9), "≥ 89.22% · 90% one-sided");
  assert.equal(reliabilityIntervalText(0.87633, 0.95206, 0.9), "87.63%–95.21% · 90% two-sided");
  assert.equal(reliabilityBoundText(null, 0.9), null);
  assert.equal(reliabilityIntervalText(null, 0.9, 0.9), null);
});

test("the importance heading says which time it ranks at", async () => {
  const { importanceHeading } = await import("./rbdCalcText.js");
  const given = importanceHeading({ time: 8760, time_basis: "given" }, "Hours");
  assert.equal(given.at, "8,760 hours");
  assert.match(given.why, /Running time/);
  assert.match(importanceHeading({ time: 1727.09, time_basis: "reliability_90" }, "Hours").why, /falls to 90%/);
  assert.equal(importanceHeading({}, "Hours"), null);
  // A shared page has no Evaluate box to type in.
  assert.equal(importanceHeading({ time: 1727.09, time_basis: "reliability_90" }, "Hours", true).why, "where the system reliability falls to 90%");
  assert.equal(importanceHeading({ time: 500, time_basis: "given" }, "Hours", true).why, null);
});

test("the importance table is out of date when Running time says another time", () => {
  // Ranked where reliability falls to 90%; the box holds the automatic half-window.
  assert.equal(importanceOutOfDate(3398.6, 11940), true);
  // A time typed as the table shows it (four figures) is the same time.
  assert.equal(importanceOutOfDate(3398.6, 3399), false);
  assert.equal(importanceOutOfDate(6000, "6000"), false);
  // Nothing to compare.
  assert.equal(importanceOutOfDate(null, 6000), false);
  assert.equal(importanceOutOfDate(6000, null), false);
  assert.equal(importanceOutOfDate(6000, ""), false);
});

test("the band is on by default only where every block has a saved model and the diagram is small", async () => {
  const { bandDefault, BAND_AUTO_MAX_BLOCKS } = await import("./rbdCalcText.js");
  const saved = { source: "saved", modelId: "m" };
  const hand = { source: "params" };
  const c = (id, model, extra = {}) => ({ id, type: "component", data: { model, ...extra } });
  const io = [{ id: "input", type: "input", data: {} }, { id: "k", type: "knode", data: { n: 1 } }];
  assert.deepEqual(bandDefault([...io, c("a", saved), { id: "p", type: "parallel", data: { model: saved, n: 3 } }]), { on: true, reason: null });
  assert.deepEqual(bandDefault([...io, c("a", saved), c("b", hand)]), { on: false, reason: "mixed" });
  assert.deepEqual(bandDefault([...io, c("b", hand)]), { on: false, reason: "hand" });
  // A block that never fails, or a repeat of another, doesn't count.
  assert.deepEqual(bandDefault([c("a", saved), c("b", hand, { state: "working" }), c("r", null, { repeat_of: "a" })]), { on: true, reason: null });
  assert.deepEqual(bandDefault(io), { on: false, reason: "none" });
  const many = Array.from({ length: BAND_AUTO_MAX_BLOCKS + 1 }, (_, i) => c(`b${i}`, saved));
  assert.deepEqual(bandDefault(many), { on: false, reason: "big" });
});

test("every result states its bounds, or why it has none", async () => {
  const { boundsStatement } = await import("./rbdCalcText.js");
  const on = boundsStatement({ band: { level: 0.9, uncertain: [{ id: "a" }] }, asked: true });
  assert.equal(on.bounds, true);
  assert.match(on.text, /90% one-sided lower bound/);
  assert.match(on.text, /chance of surviving get a 90% one-sided lower bound/);
  assert.match(on.text, /shaded band is 90% two-sided/);
  assert.match(boundsStatement({ band: null, asked: false }).text, /90% one-sided lower bound on lives and on reliability/);
  assert.match(boundsStatement({ band: { level: 0.9, uncertain: [] }, asked: true }).text, /^No bounds: they come from blocks with a model fitted to data/);
  // A saved, fitted AFT block isn't hand-entered.
  const aft = boundsStatement({ band: { level: 0.9, uncertain: [], fixed: [{ id: "b", label: "Seal", reason: "regression (covariate) model — kept at its fitted curve" }] }, asked: true });
  assert.equal(aft.text, "No bounds: regression (covariate) blocks are kept at their fitted curve, so no band yet.");
  assert.doesNotMatch(aft.text, /by hand/);
  assert.match(boundsStatement({ band: null, asked: false, reason: "mixed" }).text, /^No bounds: some blocks' models were entered by hand, so the band is off\. Turn on/);
  assert.match(boundsStatement({ band: null, asked: false, reason: "hand" }).text, /^No bounds: they come from blocks with a model fitted to data, and every block here was typed in/);
  assert.match(boundsStatement({ band: null, asked: false }).text, /^No bounds: the confidence band is off\. Turn on Confidence band/);
  assert.match(boundsStatement({ band: null, asked: false, reason: "big" }).text, /diagram this size/);
  // With no band bound, a one-shot block's test counts still bound the chance of surviving: never "No bounds" (ANA-OSD-02).
  const shot = { level: 0.9, sf_lower: [1, 0.9996], blocks: ["Squib"] };
  const withShot = boundsStatement({ band: null, asked: false, reason: "mixed", shot });
  assert.match(withShot.text, /^One-shot bound only: the one-shot blocks' test counts give a 90% one-sided lower bound/);
  assert.match(withShot.text, /Otherwise no bounds: some blocks' models were entered by hand/);
  assert.equal(boundsStatement({ band: { level: 0.9, uncertain: [{ id: "a", from_counts: "x" }] }, asked: true, shot }).bounds, true);
});

test("the Blocks card counts blocks, and the units they stand for when that differs", async () => {
  const { blockCounts } = await import("./rbdCalcText.js");
  const graph = [
    { id: "p", type: "parallel", data: { n: 4 } },
    { id: "c", type: "component", data: {} },
    { id: "s", type: "standby", data: { spares: 2 } },
    { id: "x", type: "subsystem", data: {} },
  ];
  assert.deepEqual(blockCounts([{ id: "p", type: "parallel" }], graph), { blocks: 1, text: "4 units" });
  assert.deepEqual(blockCounts([{ id: "c", type: "component" }], graph), { blocks: 1, text: "" });
  assert.deepEqual(blockCounts(graph.map(({ id, type }) => ({ id, type })), graph), { blocks: 4, text: "8 units, plus 1 sub-system" });
});

test("a shared result without a band says so, with nothing to turn on", async () => {
  const { boundsStatement } = await import("./rbdCalcText.js");
  assert.match(boundsStatement({ band: null, asked: false, reason: "shared" }).text, /^No bounds: this result was worked out without/);
});

test("up and down over a window add up to the window as shown", async () => {
  const { upDownSplit } = await import("./rbdCalcText.js");
  // A year of 8,760 hours at 99.946% available: 4.73 h down. Up was "8,760" (three figures).
  assert.deepEqual(upDownSplit(8760, 4.7273), { down: "4.73", up: "8,755" });
  assert.deepEqual(upDownSplit(720, 0.3888), { down: "0.389", up: "719.6" });
  assert.deepEqual(upDownSplit(43800, 23.64), { down: "23.6", up: "43,776" });
  assert.deepEqual(upDownSplit(100, 0), { down: "0", up: "100" });
  assert.deepEqual(upDownSplit(100, 120), { down: "100", up: "0" });
});

test("a chance of surviving states its one-sided lower bound, its chance of failing the upper one", async () => {
  const { reliabilityBoundOf, reliabilitySentence, failureSentence, reliabilityRow } = await import("./rbdCalcText.js");
  const at = (ys) => ys[1];
  // The one-sided bound along the curve (sf_bound), at the band's level.
  const band = { level: 0.9, sf_lower: [1, 0.88, 0.7], sf_upper: [1, 0.97, 0.9], sf_bound: [1, 0.9123, 0.75] };
  const b = reliabilityBoundOf(band, at);
  assert.deepEqual(b, { value: 0.9123, level: 0.9 });
  assert.equal(reliabilitySentence(b), "(at least 0.9123, 90% one-sided)");
  assert.equal(failureSentence(b), "(at most 8.8%, 90% one-sided)");
  assert.equal(reliabilityRow(b, "sf"), "≥ 0.9123 · 90% one-sided");
  assert.equal(reliabilityRow(b, "ff"), "≤ 0.0877 · 90% one-sided");
  // Never the old two-sided lower end, which sits below it (a 95% one-sided bound).
  assert.ok(b.value > band.sf_lower[1]);
  // A result saved before the rule: the two-sided band's lower end, at the level it really is.
  assert.deepEqual(reliabilityBoundOf({ level: 0.9, sf_lower: [1, 0.88], sf_upper: [1, 0.97] }, at), { value: 0.88, level: 0.95 });
  assert.equal(reliabilitySentence(reliabilityBoundOf({ level: 0.9, sf_lower: [1, 0.88] }, at)), "(at least 0.88, 95% one-sided)");
  assert.equal(reliabilityBoundOf(null, at), null);
  assert.equal(reliabilityBoundOf({ level: 0.9, sf_bound: [1, null] }, at), null);
  assert.equal(reliabilitySentence(null), null);
});

test("a reliability shows as a percentage that never rounds up to 100%", async () => {
  const { reliabilityPct } = await import("./rbdCalcText.js");
  assert.equal(reliabilityPct(0.2205), "22.05%");
  assert.equal(reliabilityPct(0.99994), "99.994%");
  assert.equal(reliabilityPct(0.905), "90.5%");
  assert.equal(reliabilityPct(1), "100%");
  assert.equal(reliabilityPct(null), "—");
});

test("a non-repairable result's key figures: at most four tiles, the rest in Details", async () => {
  const { rbdKeyFigures } = await import("./rbdCalcText.js");
  const base = { unit: "Hours", t: 11940, r: 0.2205, mttf: 8737, blife: { b10: 3399, b50: 8286 }, counts: { blocks: 7, text: "8 units" } };
  const f = rbdKeyFigures(base);
  assert.deepEqual(f.tiles.map((x) => [x.label, x.value]), [
    ["Reliability over the first 11,940 hours", "22.05%"],
    ["Mean life (MTTF)", "8,737 hours"],
    ["B10 life", "3,399 hours"],
    ["B50 life", "8,286 hours"],
  ]);
  assert.deepEqual(f.rows, [
    { label: "Failure probability over the first 11,940 hours", value: "78%" },
    { label: "Blocks", value: "7 (8 units)" },
  ]);
  // No interpreting sentence anywhere: labels name quantities, values are numbers.
  for (const x of [...f.tiles, ...f.rows]) assert.doesNotMatch(`${x.label} ${x.value}`, /cuts|means|sure|confident/);
});

test("common cause: with and without as two tiles, at the time asked about or at the design point", async () => {
  const { rbdKeyFigures } = await import("./rbdCalcText.js");
  const ccf = { time: 3398.69, reliability_with: 0.9, reliability_without: 0.905, mttf_without: 9100,
                groups: [{ members: ["A", "B", "C"], beta: 0.1 }] };
  const base = { unit: "Hours", mttf: 8737, blife: { b10: 3399, b50: 8286 }, ccf };
  // At the time asked about: the answer is the "with" figure.
  const at = rbdKeyFigures({ ...base, t: 3399, r: 0.9 });
  assert.deepEqual(at.tiles.map((x) => [x.label, x.value]), [
    ["Reliability over the first 3,399 hours, with common cause", "90%"],
    ["Reliability over the first 3,399 hours, without common cause", "90.5%"],
    ["Mean life (MTTF), with common cause", "8,737 hours"],
    ["B10 life, with common cause", "3,399 hours"],
  ]);
  // The lives are all with common cause; the mean life without it is a Details row.
  assert.deepEqual(at.rows.slice(1), [
    { label: "B50 life, with common cause", value: "8,286 hours" },
    { label: "Mean life (MTTF), without common cause", value: "9,100 hours" },
    { label: "Common-cause groups", value: "A & B & C: β 10%" },
  ]);
  // Another time typed: both common-cause figures at their own time, after the answer.
  const other = rbdKeyFigures({ ...base, t: 11940, r: 0.2205 });
  assert.deepEqual(other.tiles.map((x) => x.label), [
    "Reliability over the first 11,940 hours",
    "Reliability over the first 3,399 hours, with common cause",
    "Reliability over the first 3,399 hours, without common cause",
    "Mean life (MTTF), with common cause",
  ]);
  assert.equal(other.tiles.length, 4);
  // No common-cause group: the lives are plain.
  assert.deepEqual(rbdKeyFigures({ ...base, ccf: null }).tiles.map((x) => x.label), ["Mean life (MTTF)", "B10 life", "B50 life"]);
});

test("key figures carry their one-sided bounds as hints; a design life at a set target is a tile", async () => {
  const { rbdKeyFigures } = await import("./rbdCalcText.js");
  const band = { level: 0.9, mttf: { lower: 900, upper: 1300, bound: 950 }, design_life: { bound: 400 } };
  const f = rbdKeyFigures({ unit: "Hours", t: 100, r: 0.9359, bound: { value: 0.8921, level: 0.9 }, mttf: 1000,
                            blife: { b10: 318, b50: 900 }, band, designLife: { time: 500, target: 0.95, from: "new" } });
  // The answer says it has no repairs in it: a repairable system is up far more of the time.
  assert.equal(f.tiles[0].hint, "≥ 89.21% · 90% one-sided · with no repairs");
  assert.equal(rbdKeyFigures({ unit: "Hours", t: 100, r: 0.9359 }).tiles[0].hint, "with no repairs");
  assert.equal(rbdKeyFigures({ kind: "first_failure", unit: "Hours", t: 100, r: 0.9359 }).tiles[0].hint, null);
  assert.equal(f.tiles[1].hint, "≥ 950 hours · 90% one-sided");
  assert.deepEqual(f.tiles.map((x) => x.label), ["Reliability over the first 100 hours", "Mean life (MTTF)", "B10 life", "Design life at 95% reliability"]);
  assert.equal(f.rows[0].value, "6.4% · ≤ 11% · 90% one-sided");
  // At 90% the design life is the B10 life: once.
  const same = rbdKeyFigures({ unit: "Hours", mttf: 1000, blife: { b10: 318, b50: 900 }, designLife: { time: 318, target: 0.9 } });
  assert.deepEqual(same.tiles.map((x) => x.label), ["Mean life (MTTF)", "B10 life", "B50 life"]);
  // A repairable diagram's time to first stoppage.
  const ff = rbdKeyFigures({ kind: "first_failure", unit: "Hours", t: 200, r: 0.1353, mttf: 100 });
  assert.deepEqual(ff.tiles.map((x) => [x.label, x.value]), [["Chance of no stoppage over the first 200 hours", "13.53%"], ["Mean time to first failure", "100 hours"]]);
});

test("a shared diagram reads R(t) at its owner's time, else mid-axis", () => {
  assert.equal(publicEvalTime(4000, [0, 22870, 45740]), 4000);
  assert.equal(publicEvalTime(null, [0, 22870, 45740]), 22870);
  assert.equal(publicEvalTime(undefined, []), null);
});

test("the result card says exact and free, or which blocks were simulated and from how many lifetimes", async () => {
  const { reliabilityMethod } = await import("./rbdCalcText.js");
  assert.deepEqual(reliabilityMethod({ system: {} }).method, "exact");
  assert.match(reliabilityMethod({}).text, /No simulation\. Free\./);
  const sim = reliabilityMethod({ simulated: { blocks: [{ label: "Generators", lives: 200000, half_width: 0.003 }] } });
  assert.equal(sim.method, "simulated");
  assert.equal(sim.text, "“Generators” simulated from 200,000 lifetimes (Pro); the rest of the diagram exact.");
  assert.equal(reliabilityMethod({ first_failure: { exact: true } }), null);
  assert.equal(reliabilityMethod(null), null);
});

test("hours down a year and stops a year keep 3–4 significant figures (ANA-RBD-33)", async () => {
  const { downtimeText, failureFrequencyText } = await import("./rbdCalcText.js");
  // Three filters (MTBF 2,000 h, MTTR 8 h) in series with a duty pair of pumps (1,500 h, 24 h):
  // unavailability 0.012150 → 106.4 h a year, not "110 h".
  const u = 1 - (2000 / 2008) ** 3 * (1 - (24 / 1524) ** 2);
  assert.equal(downtimeText(u * 8760), "106 h");
  assert.equal(downtimeText(0.0496), "2.98 min");
  // Stops: 1 / (mean up 658.0 h + mean down 8.09 h) = 0.001501 /hour = 13.15 a year.
  const freq = 1 / (658.0 + 8.09);
  assert.equal(failureFrequencyText(freq, "hours", 1), "0.001501 /hour (13.15 a year)");
  assert.equal(failureFrequencyText(freq, "cycles", null), "0.001501 /cycle");
});

test("a shared diagram's answer line: at the owner's time, then the lives", async () => {
  const { publicRbdAnswer } = await import("./rbdCalcText.js");
  const analysis = { unit: "Hours", time: [0, 500, 1000], system: { sf: [1, 0.9, 0.7] }, mttf: 1500, blife: { b10: 500, b50: 1400 } };
  assert.deepEqual(publicRbdAnswer({ evaluated_at: 1000, analysis }),
    ["Reliability over the first 1,000 hours 70%", "Mean life (MTTF) 1,500 hours", "B10 life 500 hours"]);
  // Nobody chose a time: the lives, never a reliability at the middle of the chart, lead.
  assert.deepEqual(publicRbdAnswer({ evaluated_at: null, analysis }),
    ["Mean life (MTTF) 1,500 hours", "B10 life 500 hours", "B50 life 1,400 hours"]);
  assert.deepEqual(publicRbdAnswer({ analysis: { ...analysis, kind: "repairable" } }), []);
  assert.deepEqual(publicRbdAnswer({ analysis: null }), []);
});

test("a shared page's tiles: a reliability at a time nobody chose is under Details and says so", () => {
  const given = { unit: "Hours", t: 28430, r: 0.06876, mttf: 11200, blife: { b10: 1610 } };
  assert.equal(rbdKeyFigures(given).tiles[0].label, "Reliability over the first 28,430 hours");
  const { tiles, rows } = rbdKeyFigures({ ...given, timeChosen: false });
  assert.deepEqual(tiles.map((f) => f.key), ["mttf", "b10"]);
  assert.deepEqual(rows.find((f) => /^Reliability/.test(f.label)), { label: "Reliability over the first 28,430 hours",
    value: "6.876% (no time was chosen: this is the middle of the chart · with no repairs)" });
  assert.match(boundsStatement({ band: null, asked: false, reason: "shared-hand" }).text, /every block here was typed in\.$/);
});

test("the importance table ranks by what there is to gain, equal blocks in the diagram's order", () => {
  const imp = { birnbaum: { motor: 0.6, drive: 0.795, gearbox: 0.65 }, improvement_potential: { motor: 0.05, drive: 0.21, gearbox: 0.092 } };
  assert.deepEqual(importanceOrder(imp), ["drive", "gearbox", "motor"]);
  assert.deepEqual(importanceOrder({ birnbaum: { a: 1, b: 1, c: null } }), ["a", "b", "c"]);
  assert.deepEqual(importanceOrder(null), []);
});

test("folded, the importance table says which block has the most to gain", () => {
  const imp = { birnbaum: { a: 0.9, b: 0.2, c: 0.2 }, improvement_potential: { a: 0.05678, b: 0.0406, c: 0.0406 } };
  assert.equal(mostToGain(imp, { a: "Controller" }), "Most to gain: Controller, +0.0568");
  assert.equal(mostToGain({ ...imp, improvement_potential: { a: 0, b: 0.0406, c: 0.0406 } }), "Most to gain: 2 blocks alike, +0.0406 each");
  assert.equal(mostToGain({ birnbaum: { a: 0 }, improvement_potential: { a: 0 } }), "");
  assert.equal(mostToGain(null), "");
});

test("folded, the path and cut sets say how many and which block fails the system alone", () => {
  const structure = { min_path_sets: [["C", "A"], ["C", "B"]], n_min_path_sets: 2, min_cut_sets: [["C"], ["A", "B"]], single_points: ["C"] };
  assert.equal(setsInShort(structure), "2 path sets, 2 cut sets · Single point of failure: C");
  assert.equal(setsInShort({ ...structure, single_points: ["A", "B", "C", "D", "E"] }),
    "2 path sets, 2 cut sets · Single points of failure: A, B, C and 2 more");
  assert.equal(setsInShort({ ...structure, n_min_path_sets: 12000, cut_sets_complete: false, cut_sets_max_order: 2, single_points: [] }),
    "12,000 path sets, cut sets of up to 2 blocks");
});

test("a diagram of one-shot blocks alone: one chance, no time and no life", () => {
  const { tiles, rows } = rbdKeyFigures({ unit: "Hours", r: 0.84645, blife: { b10: 0, b50: null }, anyTime: true });
  assert.deepEqual(tiles.map((f) => [f.label, f.value]), [["Reliability", reliabilityPct(0.84645)]]);
  assert.deepEqual(rows.map((f) => f.label), ["Failure probability"]);
  assert.equal(importanceHeading({ time: 0.15 }, "Hours", false, true), null);
  assert.match(reliabilityMethod({ any_time: true }).text, /the running time doesn't change it/);
  const shared = publicRbdAnswer({ analysis: { any_time: true, time: [0, 1], system: { sf: [0.9, 0.9] }, mttf: null, blife: {} } });
  assert.deepEqual(shared, [`Reliability ${reliabilityPct(0.9)}`]);
});

test("a shared network's answer line: the chance at its time, then the mean time until they part", () => {
  const analysis = { kind: "network", unit: "Years", t: 1, reliability: 0.98979, mttf: 10.42 };
  assert.deepEqual(publicRbdAnswer({ analysis }), ["Reliability at 1 year 98.98%", "Mean time until its points part 10.4 years"]);
  assert.deepEqual(publicRbdAnswer({ analysis: { ...analysis, t: 4.68, mttf: null } }), ["Reliability at 4.68 years 98.98%"]);
});
