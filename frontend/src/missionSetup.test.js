import { test } from "node:test";
import assert from "node:assert/strict";
import {
  builtStartLabel,
  DEFAULT_SETUP, boundText, lengthLine, rangeShort, clockOf, withClock, phaseShown, phaseStored, chanceOf, missionLength, calendarText, runsOnBody, runsOnOptions, sameSetup, setupBody,
  assumedLines, assumedShort, builtOrder, builtToo, togetherLabel, setupErrors, setupForm, pastBody, startBlocks, startLine, withPast, missionStale,
} from "./missionSetup.js";

test("a setup is checked field by field and sent with numbers as numbers", () => {
  assert.deepEqual(setupErrors(DEFAULT_SETUP), {});
  assert.ok(setupErrors({ ...DEFAULT_SETUP, start: "" }).start);
  assert.ok(setupErrors({ ...DEFAULT_SETUP, length: { value: "", unit: "months" } }, { withLength: true }).length);
  assert.deepEqual(setupErrors({ ...DEFAULT_SETUP, length: { value: "10", unit: "hours" } }, { withLength: true }), {});
  // A length in the other clock's units: refused, saying which units this clock takes.
  assert.match(setupErrors({ ...DEFAULT_SETUP, length: { value: "12", unit: "months" } }, { withLength: true }).length, /operating hours/);
  assert.deepEqual(setupErrors({ ...DEFAULT_SETUP, clock: "calendar", length: { value: "12", unit: "months" } }, { withLength: true }), {});
  const own = { clock: "calendar", start: "2026-12-01", calendar: { linked: false, hours_per_day: "8", days_per_week: "5" }, from: "today" };
  assert.deepEqual(setupErrors(own), {});
  assert.ok(setupErrors({ ...own, calendar: { linked: false, hours_per_day: "30", days_per_week: "5" } }).calendar);
  assert.ok(setupErrors({ ...own, calendar: { linked: false, hours_per_day: "8", days_per_week: "5.5" } }).calendar);
  assert.deepEqual(setupBody(own), { clock: "calendar", start: "2026-12-01", calendar: { hours_per_day: 8, days_per_week: 5 }, from: "today" });
  assert.deepEqual(setupBody({ ...DEFAULT_SETUP, label: " flight  hours " }), { clock: "operating", label: "flight hours", start: "now", calendar: { linked: true }, from: "new" });
  // As saved, back into the form, and compared.
  const back = setupForm({ start: "2026-12-01", calendar: { hours_per_day: 8, days_per_week: 5 }, from: "today" });
  assert.ok(sameSetup(back, own));
  assert.ok(!sameSetup(back, DEFAULT_SETUP));
  assert.deepEqual(setupForm(null), DEFAULT_SETUP);
});

test("the starting state's what-ifs: parts renewed and each block's stress so far (#906, #909)", () => {
  const v = { ...DEFAULT_SETUP, from: "today", renew: ["b", "a", "b"], stress_so_far: { a: { temp_C: "75", load: "" }, b: { temp_C: "60 °C" }, c: { x: " " } } };
  assert.deepEqual(setupBody(v), { clock: "operating", start: "now", calendar: { linked: true }, from: "today", renew: ["a", "b"],
    stress_so_far: { a: { temp_C: 75 }, b: { temp_C: "60 °C" } } });
  assert.equal(pastBody({ a: { t: "" } }), null);
  const back = setupForm({ from: "today", calendar: { linked: true }, renew: ["a", "b"], stress_so_far: { a: { temp_C: 75 }, b: { temp_C: "60 °C" } } });
  assert.ok(sameSetup(back, v));
  assert.ok(!sameSetup(back, { ...v, renew: [] }));
  // Only aged blocks are offered, each with the covariates its phases set.
  const ages = [{ block: "a", label: "Coil", age: 3000, unit: "hours" }, { block: "b", label: "Pump", age: null }, { block: "c", label: "Leg", age: 0 }];
  const covs = [{ name: "Temperature", unit: "K", entered_unit: "°C", blocks: [{ id: "a", key: "temp_C" }] },
    { name: "Load", unit: "", blocks: [{ id: "a", key: "load" }, { id: "z", key: "load" }] }];
  assert.deepEqual(startBlocks(ages, covs), [{ block: "a", label: "Coil", age: 3000, unit: "hours",
    keys: [{ key: "temp_C", name: "Temperature", unit: "°C" }, { key: "load", name: "Load", unit: "" }] }]);
  // The builder's As of now: only aged blocks take it.
  assert.deepEqual(withPast({ a: { age: 3000 }, b: { failed: true } }, { a: { temp_C: "75 °C" }, b: { temp_C: "60" } }),
    { a: { age: 3000, stress_so_far: { temp_C: "75 °C" } }, b: { failed: true } });
  assert.equal(withPast(null, { a: { t: 1 } }), null);
});

test("a mission's clock: saved before the choice, switched, and its phases on it", () => {
  assert.equal(clockOf(null), "operating");
  assert.equal(clockOf({ start: "now", calendar: { linked: true } }), "operating");
  assert.equal(clockOf({ start: "2026-12-01", calendar: { linked: true } }), "calendar");
  assert.equal(clockOf({ start: "now", calendar: { hours_per_day: 8, days_per_week: 5 } }), "calendar");
  assert.deepEqual(withClock({ ...DEFAULT_SETUP, length: { value: "10", unit: "hours" } }, "calendar").length, { value: "10", unit: "months" });
  assert.deepEqual(withClock({ ...DEFAULT_SETUP, clock: "calendar", length: { value: "2", unit: "weeks" } }, "calendar").length.unit, "weeks");
  // A 2,087-hour phase at 40/7 h a day, shown in months, and typed back.
  const conv = { clock: "calendar", perDay: 40 / 7, calUnit: "months", unit: "hours", label: "operating hours" };
  assert.equal(Number(phaseShown(365.25 * 40 / 7, conv).value.toFixed(6)), 12);
  assert.equal(Number(phaseStored("12", conv)), Number((365.25 * 40 / 7).toPrecision(10)));
  assert.deepEqual(phaseShown(8.8, { clock: "operating", label: "flight hours" }), { value: 8.8, unit: "flight hours" });
  assert.equal(phaseStored("8.8", { clock: "operating" }), "8.8");
  const sortie = { kind: "operating", length: 10, label: "flight hours" };
  assert.equal(lengthLine(sortie), "Mission length: 10 flight hours");
  assert.equal(chanceOf(sortie), "chance of completing a 10-flight-hour mission");
  assert.equal(missionLength({ kind: "calendar", length: 2087, label: "operating hours", calendar_length: { value: 12, unit: "months" } }), "12 months");
});

test("runs on: every saved non-repairable RBD here and below, then the tree (or a leaf's model)", () => {
  const rows = new Map([
    ["site", { key: "site", type: "pos", ref: { name: "Site" }, kids: ["st"], rbds: [] }],
    ["st", { key: "st", type: "pos", ref: { name: "Pump station" }, kids: ["pa"], rbds: [
      { link_id: "L1", rbd: { id: "r1", name: "Station RBD" } },
      { link_id: "L2", rbd: { id: "r2", name: "Station — Duty", mission_rbd: true } },
      { link_id: "L3", rbd: { id: "r3", name: "Repairable", repairable: true } },
    ] }],
    ["pa", { key: "pa", type: "pos", ref: { name: "Pump A" }, kids: [], rbds: [], hasModel: true }],
  ]);
  assert.deepEqual(runsOnOptions(rows, "site").map((o) => [o.value, o.hint]),
    [["rbd:L1", "At Pump station"], ["tree", runsOnOptions(rows, "site")[1].hint]]);
  assert.deepEqual(runsOnOptions(rows, "st").map((o) => o.value), ["rbd:L1", "tree"]);
  // The tree option keeps the tree's redundancy sets: never called "in series" outright.
  const tree = runsOnOptions(rows, "st")[1];
  assert.equal(tree.label, "Built from its positions");
  assert.match(tree.hint, /Redundancy sets marked in the tree are kept/);
  assert.deepEqual(runsOnOptions(rows, "pa").map((o) => o.value), ["model"]);
  assert.deepEqual(runsOnBody("rbd:L1"), { linkId: "L1" });
  assert.deepEqual(runsOnBody("tree"), { tree: true });
  assert.deepEqual(runsOnBody("model"), {});
});

test("the answers as labelled figures: the bound and the range saying which side", () => {
  assert.equal(lengthLine(null, 30, "hours"), "Mission length: 30 hours");
  assert.equal(boundText({ value: 0.97, lower_bound: { lower: 0.952, confidence: 0.9 } }), "≥ 95.2% · 90% one-sided");
  assert.equal(boundText({ value: 0.97, lower_bound: null, bound_note: "No bound yet." }), "No bound yet.");
  assert.match(rangeShort({ lower: 0, upper: 0, p_any: 0.0233, runs: 2000 }), /missions with a failure: 2\.33%$/);
  assert.match(rangeShort({ lower: 0, upper: 0, p_any: 0, runs: 2000 }), /missions with a failure: 0 of 2,000$/);
  assert.equal(rangeShort({ lower: 1, upper: 4 }), "1–4 part failures · 90% two-sided");
  // A sortie mission's range of 0 to 0 : written once, never "0–0", and never a bare "0" (FLT-J08).
  assert.equal(rangeShort({ lower: 0, upper: 0, p_any: 0, runs: 2000 }), "0 part failures · 90% two-sided · missions with a failure: 0 of 2,000");
  assert.equal(rangeShort({ lower: 1, upper: 1 }), "1 part failure · 90% two-sided");
  // FLT-J08: the exact share agrees with the chance (97.79% → 2.21%) ...
  assert.equal(rangeShort({ lower: 0, upper: 0, p_any: 1 - 0.9779, p_any_simulated: false, runs: 2000 }),
    "0 part failures · 90% two-sided · missions with a failure: 2.21%");
  // ... and a simulated share (redundancy) says it's simulated part failures, not the complement.
  assert.equal(rangeShort({ lower: 0, upper: 0, p_any: 0.017, p_any_simulated: true, runs: 2000 }),
    "0 part failures · 90% two-sided · simulated missions with a part failure: 1.7% of 2,000");
  assert.doesNotMatch(rangeShort({ lower: 0, upper: 0, p_any: 0.0005, runs: 2000 }), /0–0/);
  assert.equal(calendarText({ start: "2026-12-01", end: "2026-12-15", clock: { text: "its own duty: 8 h a day, 5 days a week" } }),
    "1 Dec 2026 to about 15 Dec 2026 · its own duty: 8 h a day, 5 days a week");
});

test("#990: a position with something fitted at it or inside starts its new missions As today", async () => {
  const { hasFitted } = await import("./missionSetup.js");
  const rows = new Map([
    ["top", { type: "pos", kids: ["a", "b"], ref: {} }],
    ["a", { type: "pos", kids: [], ref: {} }],
    ["b", { type: "pos", kids: ["c"], ref: {} }],
    ["c", { type: "pos", kids: [], ref: { item: { id: "i" } } }],
    ["design", { type: "pos", kids: [], ref: {} }],
  ]);
  assert.equal(hasFitted(rows, "top"), true);
  assert.equal(hasFitted(rows, "a"), false);
  assert.equal(hasFitted(rows, "design"), false);
});

test("a blank duration is shown blank, not as 0", () => {
  assert.equal(phaseShown("", { label: "flight hours" }).value, null);
  assert.equal(phaseShown(null).value, null);
  assert.equal(phaseShown("0").value, 0);
});

test("the Starting state's what-ifs are worked out unsaved (SUP-MIS-04)", async () => {
  const { sameButStartingState, whatIfBody, whatIfToSend } = await import("./missionSetup.js");
  const saved = { ...DEFAULT_SETUP, from: "today" };
  const renewed = { ...saved, renew: ["pump"] };
  assert.ok(sameButStartingState(renewed, saved));
  assert.ok(sameButStartingState({ ...saved, from: "new", stress_so_far: { g1: { load: "1.2" } } }, saved));
  assert.ok(!sameButStartingState({ ...saved, label: "flight hours" }, saved));
  assert.deepEqual(whatIfBody(renewed), { renew: ["pump"], stress_so_far: {} });
  assert.deepEqual(whatIfToSend(renewed, saved), { renew: ["pump"], stress_so_far: {} });
  assert.equal(whatIfToSend(saved, saved), null);
  assert.deepEqual(whatIfToSend({ ...saved, stress_so_far: { g1: { load: "1.2" } } }, saved),
                   { renew: [], stress_so_far: { g1: { load: 1.2 } } });
});

test("blocks taken as new as today are named (MNE-RED-01)", async () => {
  const { takenAsNewText } = await import("./missionSetup.js");
  const answers = { setup: { from: "today" }, start_ages: [
    { block: "a", label: "Fan 1", age: 9000 }, { block: "b", label: "Dosing pump A", age: null, reason: "nothing is fitted" },
    { block: "c", label: "Heater", age: 0, renewed: true }] };
  assert.equal(takenAsNewText(answers), "Taken as new, with no age to read: Dosing pump A. Starting ages says why for each.");
  assert.equal(takenAsNewText({ ...answers, setup: { from: "new" } }), "");
  assert.equal(takenAsNewText({ setup: { from: "today" }, start_ages: [{ label: "x", age: 3 }] }), "");
});

// SYS-HND-01: the editor (Calculate) says a mission is out of date as the answers do, from any read.
test("a mission's out-of-date flag is read from Calculate, the answers or its detail", () => {
  const stale = { position_id: "p1", blocks: [{ id: "a", label: "Pump A", was: "Pump A design", now: "Pump field fit" }] };
  assert.equal(missionStale({}), null);
  assert.equal(missionStale({ result: { method: "exact" }, detail: { summary: {} } }), null);
  assert.equal(missionStale({ result: { out_of_date: stale } }), stale);
  assert.equal(missionStale({ answers: { out_of_date: stale } }), stale);
  assert.equal(missionStale({ detail: { summary: { out_of_date: stale } } }), stale);
  assert.equal(missionStale({ result: { out_of_date: { blocks: [] } } }), null);
});

test("as today never claims items' ages for a block taken as new; it names them (FLT-J08)", () => {
  const today = { setup: { from: "today" } };
  assert.equal(startLine({ setup: { from: "new" } }), "Every block starts new.");
  assert.equal(startLine({ ...today, start_ages: [{ label: "Final drive", age: 6240 }] }), "Blocks start at their items' ages today.");
  assert.equal(startLine({ ...today, start_ages: [{ label: "Final drive", age: 6240 }, { label: "Brake", age: null }] }),
    "Blocks start at their items' ages today, except Brake: taken as new, with no age to read.");
  assert.match(startLine({ setup: { from: "today", no_ages: true } }), /every block starts new/);
});

test("a built item with no ages says its figure is from new, not As today (FLT-J02)", () => {
  assert.equal(builtStartLabel({ start: "today" }), "As today");
  assert.equal(builtStartLabel({ start: "today", no_ages: true }), "From new (no ages recorded)");
  assert.equal(builtStartLabel({ start: "today", taken_as_new: ["Pump", "Engine"], parts: 5 }),
    "As today, 2 of 5 parts taken as new (no age recorded)");
  assert.equal(builtStartLabel({ start: "new" }), "New");
  assert.equal(builtStartLabel({ start: "today", message: "Its mission can't be opened." }), "Its mission can't be opened.");
});

test("built items: the lowest chance first, one with no ages recorded never ahead as the best", () => {
  const rows = [{ serial: "HT-01", chance: 0.998, no_ages: true }, { serial: "HT-02", chance: 0.9117 }, { serial: "HT-03", chance: null },
    { serial: "HT-04", chance: 0.9355 }, { serial: "HT-05", chance: 0.9, taken_as_new: ["Engine"], parts: 5 }];
  assert.deepEqual(builtOrder(rows).map((r) => r.serial), ["HT-02", "HT-04", "HT-05", "HT-01", "HT-03"]);
  assert.deepEqual(builtOrder(null), []);
});

test("all together names the items counted with parts taken as new", () => {
  assert.equal(togetherLabel({ chance: 0.8 }), "Independent");
  assert.equal(togetherLabel({ chance: 0.9, taken_as_new: ["HT-01", "HT-03"] }), "Counts HT-01, HT-03 with parts taken as new (no age recorded)");
  assert.match(togetherLabel({ taken_as_new: ["a", "b", "c", "d", "e", "f"] }), /^Counts a, b, c, d and 2 more with/);
});

test("the parts that start new are listed once, in Starting ages", () => {
  const assumed = ["Starts new, with no age to read: Engine (nothing is fitted).", "Planned maintenance isn't counted yet."];
  assert.deepEqual(assumedLines({ setup: { from: "today" }, start_ages: [{ label: "Engine", age: null }], assumed }), [assumed[1]]);
  assert.deepEqual(assumedLines({ setup: { from: "today" }, assumed }), assumed);
});

test("a new mission on a design names the items that each get it", () => {
  assert.equal(builtToo([]), "");
  assert.equal(builtToo(["HT-01"]), "The item built from it, HT-01, gets this mission too, from its own ages.");
  assert.equal(builtToo(["HT-01", "HT-02", "HT-03"]), "The 3 items built from it, HT-01, HT-02 and HT-03, each get this mission too, each from its own ages.");
  assert.match(builtToo(["1", "2", "3", "4", "5", "6", "7"]), /^The 7 items built from it, 1, 2, 3, 4 and 3 more, each/);
});

test("how the answers were worked out, in a few words", () => {
  assert.equal(assumedShort({ phases: 1, setup: { from: "new" } }), "1 phase, every block from new");
  assert.equal(assumedShort({ phases: 3, setup: { from: "today" }, start_ages: [{ age: 10 }] }), "3 phases, from today's ages");
  assert.equal(assumedShort({ phases: 3, setup: { from: "today" }, start_ages: [{ age: 10 }, { age: null }] }), "3 phases, from today's ages where there are any");
  assert.equal(assumedShort({ phases: 1, setup: { from: "today", no_ages: true } }), "1 phase, every block from new");
});
