import { test } from "node:test";
import assert from "node:assert/strict";
import {
  CHIPS, COLUMN, COLUMNS, DEFAULT_COLUMNS, FIELDS, SCORE_ERROR, addSums, anyDue, apSummary, blankSums, changedText, checkValue, chipCounts, fmeaCounts, loadPrefs, modeSums,
  nextSort, pastedCells, phoneLine, rpnAtLeast, rpnCount, rpnLabel, rpnMinOf, rateSourceText, savePrefs, scoredWords, siblingOrder, tableCols, usualCols, withTableCols,
} from "./fmeaWorksheet.js";
import { buildDisplay, flatten } from "./assetTree.js";
import { graftFmea } from "./explorerFmea.js";

const mode = (id, extra = {}) => ({ type: "mode", key: id, ref: { id, text: id, ...extra }, sum: blankSums() });
const SCORED = { severity: 9, occurrence: 4, detection: 6, rpn: 216, ap: "H", action: "Seal it", action_status: "open",
  failure_rate: 8e-5, mode_ratio: 0.5, loss_probability: 1, operating_time: 100, cm: 0.004, severity_class: "I" };

test("the FMEA preset: the worksheet's columns in order, with the criticality; the figures behind it and the RCM ones off; every column id is a field the API takes", () => {
  assert.deepEqual(DEFAULT_COLUMNS, ["failure", "cause", "effect_local", "effect_next", "effects", "detection_method", "severity", "occurrence", "detection",
    "rpn", "ap", "cm", "action", "action_owner", "action_due", "action_status"]);
  for (const c of COLUMNS) {
    if (c.edit && !c.rcm && c.id !== "name") assert.ok(FIELDS.has(c.field), `${c.id} writes a field the API takes`);
    assert.ok(c.label && c.width >= c.min, c.id);
  }
  assert.ok(COLUMN.consequence.rcm && COLUMN.decision.rcm && COLUMN.task.rcm);
  assert.equal(COLUMN.failure.edit, undefined); // read-only: from the RCM tab
  assert.ok(COLUMN.failure.title.includes("RCM tab"));
  // The usual set follows the width: a wide window the whole preset; a medium
  // one without the two middle effects, the detection method and the owner; a laptop keeps the
  // cause, end effect, scores, RPN, AP and the action.
  assert.deepEqual(usualCols({ wide: true }), DEFAULT_COLUMNS);
  assert.deepEqual(usualCols(), DEFAULT_COLUMNS.filter((id) => !["effect_local", "effect_next", "detection_method", "action_owner"].includes(id)));
  assert.deepEqual(usualCols({ narrow: true }), ["cause", "effects", "severity", "occurrence", "detection", "rpn", "ap", "cm", "action"]);
  // The due date waits until an action has one: an empty column took the others' room.
  assert.deepEqual(usualCols({ due: false }), usualCols().filter((id) => id !== "action_due"));
  assert.ok(tableCols({ colsChosen: true, cols: ["action_due"] }, { due: false }).includes("action_due"));
  const tree = (m) => ({ rows: new Map([["p", { type: "pos", key: "p", ref: {} }], ["m", mode("m", m)]]) });
  assert.equal(anyDue(tree({})), false);
  assert.equal(anyDue(tree({ action_due: "2026-12-01" })), true);
});

test("a heading and what a level adds up fit the column's least width", () => {
  // Measured in the table's type (IBM Plex Sans, 12 px, 600): the words, the cell's padding and the sort button's.
  const NEEDS = { failure: 114, cm: 100, ap: 113, action: 52, action_status: 52, effects: 73 };
  for (const [id, w] of Object.entries(NEEDS)) assert.ok(COLUMN[id].min >= w, `${id}: ${COLUMN[id].min}`);
  assert.equal(COLUMN.action.head, "Action");
  assert.equal(COLUMN.action.label, "Recommended action"); // the Columns menu, the details and the exports
});

test("the cells, as text: scores, RPN, AP, the action's status, criticality to three figures; a parent row's roll-ups", () => {
  const m = mode("m", SCORED);
  const t = (id, r = m) => COLUMN[id].text(r);
  assert.equal(t("severity"), "9");
  assert.equal(t("rpn"), "216");
  assert.equal(t("ap"), "High");
  assert.equal(t("action_status"), "Open");
  assert.equal(COLUMN.action_status.text(mode("n", { action: "Seal it" })), "Open"); // no status yet: still to do, as the counts have it
  assert.equal(COLUMN.action_status.text(mode("n")), "");
  assert.equal(t("cm"), "0.004 in 100 h");
  assert.equal(t("failure_rate"), "0.00008");
  assert.equal(t("severity_class"), "I Catastrophic");
  // A mode the server didn't score: RPN from its scores; AP only from the server.
  const half = mode("h", { severity: 9, occurrence: 4, detection: 6 });
  assert.equal(t("rpn", half), "216");
  assert.equal(t("ap", half), "");
  assert.equal(t("rpn", mode("u", { severity: 9 })), "");
  // A function row: the counts inside it.
  const fn = { type: "fn", key: "f", ref: { id: "f", text: "Fly" }, sum: addSums(addSums(addSums(blankSums(), modeSums(SCORED)), modeSums({ severity: 5, occurrence: 6, detection: 1, rpn: 30, ap: "M" })), modeSums({ text: "x" })) };
  assert.equal(t("cause", fn), "2 of 3 scored");
  assert.equal(t("rpn", fn), "216");
  assert.equal(t("ap", fn), "1 high · 1 medium");
  assert.equal(t("cm", fn), "0.004");
  assert.equal(t("action_status", fn), "1 open");
  assert.equal(t("severity", fn), "");
  assert.equal(scoredWords(fn.sum), "2 of 3 scored");
  assert.equal(apSummary({ low: 2 }), "2 low");
  assert.equal(apSummary({}), "");
});

test("a mode's counts, and how they add up (max_rpn the greatest, cr the sum)", () => {
  const c = fmeaCounts(SCORED);
  assert.deepEqual(c, { scored: 1, high: 1, medium: 0, low: 0, max_rpn: 216, cr: 0.004, with_cm: 1, action_open: 1 });
  assert.equal(fmeaCounts({ action: "Do it", action_status: "done" }).action_open, 0);
  assert.equal(fmeaCounts({ action: "  ", action_status: "open" }).action_open, 0);
  assert.equal(fmeaCounts({}).max_rpn, null);
  const s = addSums(addSums(blankSums(), fmeaCounts(SCORED)), fmeaCounts({ severity: 1, occurrence: 1, detection: 1, cm: 0.001 }));
  assert.equal(s.max_rpn, 216);
  assert.equal(s.scored, 2);
  assert.ok(Math.abs(s.cr - 0.005) < 1e-12);
  assert.ok("modes" in modeSums(SCORED) && "undecided" in modeSums(SCORED)); // the RCM's counts come along
});

test("cells checked as the server checks them: scores 1–10, shares 0–1, a rate ≥ 0, a time > 0, a date, a choice; blank clears", () => {
  const row = mode("m");
  assert.deepEqual(checkValue("severity", row, "9"), { value: 9 });
  assert.deepEqual(checkValue("severity", row, "0"), { error: SCORE_ERROR.severity });
  assert.deepEqual(checkValue("occurrence", row, "4.5"), { error: SCORE_ERROR.occurrence });
  assert.deepEqual(checkValue("detection", row, "11"), { error: SCORE_ERROR.detection });
  assert.deepEqual(checkValue("detection", row, ""), { value: null });
  assert.deepEqual(checkValue("mode_ratio", row, "0.5"), { value: 0.5 });
  assert.ok(checkValue("mode_ratio", row, "1.5").error.includes("between 0 and 1"));
  assert.ok(checkValue("loss_probability", row, "-1").error);
  assert.deepEqual(checkValue("failure_rate", row, "2e-5"), { value: 2e-5 });
  assert.ok(checkValue("failure_rate", row, "-2").error);
  assert.ok(checkValue("failure_rate", row, "abc").error.includes("must be a number"));
  assert.deepEqual(checkValue("operating_time", row, "100"), { value: 100 });
  assert.ok(checkValue("operating_time", row, "0").error.includes("more than 0"));
  assert.deepEqual(checkValue("action_due", row, "2026-12-01"), { value: "2026-12-01" });
  assert.deepEqual(checkValue("action_due", row, "1/12/2026"), { error: "The due date is a date (YYYY-MM-DD)." });
  assert.deepEqual(checkValue("action_due", row, "2026-02-30"), { error: "The due date is a date (YYYY-MM-DD)." });
  assert.deepEqual(checkValue("action_status", row, "done"), { value: "done" });
  assert.ok(checkValue("action_status", row, "closed").error);
  assert.deepEqual(checkValue("rate_source", row, ""), { value: null });
  assert.deepEqual(checkValue("severity_class", row, "II"), { value: "II" });
  assert.deepEqual(checkValue("cause", row, "  Dust  "), { value: "Dust" });
  assert.deepEqual(checkValue("cause", row, ""), { value: null });
  // The RCM's own columns and the name go through the RCM's checks.
  assert.deepEqual(checkValue("consequence", row, "safety"), { value: "safety" });
  assert.ok(checkValue("name", row, "").error.includes("needs a description"));
});

test("the chips: High priority, Medium priority, Not scored, Has an action open; on the FME(C)A tab only", () => {
  assert.deepEqual(CHIPS.map((c) => c.label), ["High priority", "Medium priority", "Not scored", "Has an action open"]);
  assert.ok(CHIPS.every((c) => c.rcmOnly && c.tab === "fmea"));
  const by = Object.fromEntries(CHIPS.map((c) => [c.id, c.test]));
  const hi = mode("h", SCORED);
  assert.ok(by["ap-high"](hi) && !by["ap-medium"](hi) && !by.unscored(hi) && by["action-open"](hi));
  const none = mode("n", {});
  assert.ok(by.unscored(none) && !by["action-open"](none));
  assert.ok(by["ap-medium"](mode("m", { ap: "M" })));
  assert.ok(!by.unscored({ type: "fn", ref: {}, sum: blankSums() }));
});

test("the phone's second line: the scores, RPN, AP and status; a parent's roll-up", () => {
  assert.equal(phoneLine(mode("m", SCORED)), "S 9 · O 4 · D 6 · RPN 216 · High · Cm 0.004 · Open");
  assert.equal(phoneLine(mode("p", { severity: 9 })), "S 9 · not fully scored");
  assert.equal(phoneLine(mode("n", {})), "Not scored");
  const fn = { type: "fn", ref: {}, sum: addSums(addSums(blankSums(), modeSums(SCORED)), modeSums({})) };
  assert.equal(phoneLine(fn), "1 of 2 scored · 1 high");
});

test("remembered on this device under its own key, columns and widths; unknown columns dropped; broken storage is harmless", () => {
  const store = new Map();
  const storage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
  assert.deepEqual(loadPrefs(storage).cols, DEFAULT_COLUMNS);
  savePrefs({ cols: ["severity", "nope", "cm"], widths: { cause: 300, bogus: 4, name: 200 }, colsChosen: true }, storage);
  assert.ok([...store.keys()][0] === "reliafy.fmeaWorksheet");
  const p = loadPrefs(storage);
  assert.deepEqual(p.cols, ["severity", "cm"]);
  assert.deepEqual(p.widths, { cause: 300, name: 200 });
  assert.equal(p.colsChosen, true);
  const broken = { getItem: () => { throw new Error("no"); }, setItem: () => { throw new Error("no"); } };
  assert.deepEqual(loadPrefs(broken).cols, DEFAULT_COLUMNS);
  assert.doesNotThrow(() => savePrefs(p, broken));
  // The table's columns: the usual ones until chosen; then in the preset's order.
  assert.deepEqual(tableCols({ cols: DEFAULT_COLUMNS }, { wide: true }), DEFAULT_COLUMNS);
  assert.deepEqual(tableCols({ cols: DEFAULT_COLUMNS }), usualCols());
  const chosen = withTableCols({ cols: DEFAULT_COLUMNS }, ["cm", "severity", "cause"]);
  assert.deepEqual(chosen.cols, ["cause", "severity", "cm"]);
  assert.deepEqual(tableCols(chosen), ["cause", "severity", "cm"]);
  assert.deepEqual(tableCols(withTableCols(chosen, [], { reset: true }), { narrow: true }), usualCols({ narrow: true }));
});

const DATA = { positions: [{ id: "uav", name: "UAV", parent_id: null }, { id: "motor", name: "Motor", parent_id: "uav" }], locations: [], spares: [], unhomed: [] };
const RCM = { positions: [{ id: "motor", functions: [{ id: "f1", text: "Spin", modes: [
  { id: "a", text: "A", severity: 3, occurrence: 3, detection: 3, rpn: 27, ap: "L", cm: 0.5 },
  { id: "b", text: "B" },
  { id: "c", text: "C", severity: 9, occurrence: 4, detection: 6, rpn: 216, ap: "H", action_due: "2026-01-01" },
  { id: "d", text: "D", severity: 5, occurrence: 5, detection: 5, rpn: 125, ap: "M", cm: 0.1, action_due: "2025-06-01" },
] }] }] };

test("a column header sorts the failure modes under each function, blanks last, the tree kept; then the other way; then off", () => {
  const d = graftFmea(buildDisplay(DATA, "positions"), RCM);
  const open = new Set(["uav", "motor", "f1"]);
  const keys = (sort) => flatten(d, open, null, siblingOrder(d, sort)).list.map((v) => v.key);
  assert.deepEqual(keys(null), ["uav", "motor", "f1", "a", "b", "c", "d"]);
  assert.deepEqual(keys({ col: "rpn", dir: -1 }), ["uav", "motor", "f1", "c", "d", "a", "b"]);
  assert.deepEqual(keys({ col: "rpn", dir: 1 }), ["uav", "motor", "f1", "a", "d", "c", "b"]);
  assert.deepEqual(keys({ col: "ap", dir: -1 }), ["uav", "motor", "f1", "c", "d", "a", "b"]);
  assert.deepEqual(keys({ col: "cm", dir: -1 }), ["uav", "motor", "f1", "a", "d", "b", "c"]);
  assert.deepEqual(keys({ col: "action_due", dir: 1 }), ["uav", "motor", "f1", "d", "c", "a", "b"]);
  assert.deepEqual(keys({ col: "failure", dir: 1 }), ["uav", "motor", "f1", "a", "b", "c", "d"]); // all blank: the worksheet's order
  assert.equal(siblingOrder(d, { col: "nope", dir: 1 }), null);
  assert.deepEqual(nextSort(null, "rpn"), { col: "rpn", dir: -1 });
  assert.deepEqual(nextSort({ col: "rpn", dir: -1 }, "rpn"), { col: "rpn", dir: 1 });
  assert.equal(nextSort({ col: "rpn", dir: 1 }, "rpn"), null);
  assert.deepEqual(nextSort({ col: "rpn", dir: 1 }, "ap"), { col: "ap", dir: -1 });
});

test("the rate cells: the position's rate where none is typed, said as such; a typed one marked an override", () => {
  const parts = { rate_from: { source: "parts count", value: 3e-5, time_unit: "hours" }, mode_ratio: 0.5, loss_probability: 1, operating_time: 150 };
  assert.equal(COLUMN.failure_rate.text(mode("a", parts)), "0.00003");
  assert.equal(rateSourceText(parts), "Parts count");
  assert.equal(COLUMN.cm.text(mode("a", parts)), "0.00225 in 150 h");
  const typed = { failure_rate: 8e-5, rate_source: "entered", rate_from: { source: "typed", value: 8e-5, position_rate: 3e-5 } };
  assert.equal(COLUMN.failure_rate.text(mode("b", typed)), "0.00008");
  assert.equal(rateSourceText(typed), "Entered (override)");
  assert.equal(rateSourceText({ failure_rate: 8e-5, rate_source: "entered" }), "Entered");
  assert.equal(fmeaCounts(parts).with_cm, 1);
});

test("the Criticality column: Cm by hand with the operating time it's for; the position's rate; '–' and why when a figure is missing", () => {
  const t = (ref) => COLUMN.cm.text(mode("m", ref));
  const tip = (ref) => COLUMN.cm.tip(mode("m", ref));
  // By hand: β 0.5 × α 0.4 × λ 7.2e-4 /day × t 10 days = 0.00144 (the server's number, or worked out here).
  const days = { mode_ratio: 0.4, loss_probability: 0.5, operating_time: 10, time_unit: "days",
    rate_from: { source: "parts count", value: 7.2e-4, time_unit: "days", text: "From the parts count" } };
  assert.equal(t(days), "0.00144 in 10 days");
  assert.equal(t({ ...days, cm: 0.00144 }), "0.00144 in 10 days");
  assert.ok(tip(days).startsWith("Cm = β × α × λ × t = 0.5 × 0.4 × 0.00072 /days × 10 days = 0.00144"));
  assert.equal(COLUMN.cm.sort(mode("m", days)), 0.5 * 0.4 * 7.2e-4 * 10);
  // A typed rate (the override): 1 × 0.25 × 3e-5 × 200 hours = 0.0015.
  assert.equal(t({ failure_rate: 3e-5, mode_ratio: 0.25, loss_probability: 1, operating_time: 200 }), "0.0015 in 200 h");
  // Missing figures: a dash, never a number; the tooltip says which and how to get them.
  const noT = { mode_ratio: 0.2, loss_probability: 1, rate_from: days.rate_from };
  assert.equal(t(noT), "–");
  assert.equal(tip(noT), "No criticality: needs the operating time (t).");
  assert.equal(COLUMN.cm.sort(mode("m", noT)), null);
  const bare = {};
  assert.equal(t(bare), "–");
  assert.equal(tip(bare), "No criticality: needs a failure rate (λ), the mode ratio (α), the loss probability (β) and the operating time (t). "
    + "Type a rate on the mode, or give the position a parts count or a constant-rate model in use.");
  // The server's note when the position's hourly rate can't go into the mode's unit.
  const flights = { mode_ratio: 0.1, loss_probability: 1, operating_time: 50, time_unit: "flights", cm_note: "Per hour, not per flight." };
  assert.equal(tip(flights), "No criticality: needs a failure rate (λ). Per hour, not per flight.");
  // A parent row: Cr, the sum, with how many modes it covers.
  const fn = { type: "fn", key: "f", ref: { id: "f" }, sum: addSums(addSums(blankSums(), modeSums(SCORED)), modeSums({ ...noT })) };
  assert.equal(COLUMN.cm.text(fn), "0.004");
  assert.equal(COLUMN.cm.tip(fn), "Cr: the sum of Cm over the 1 failure mode inside with one");
});

test("the RPN filter: modes at or above the value, in the tree's order; blank or nonsense is no filter; the chips' counts", () => {
  assert.equal(rpnMinOf(""), null);
  assert.equal(rpnMinOf("abc"), null);
  assert.equal(rpnMinOf("0"), null);
  assert.equal(rpnMinOf("1001"), null);
  assert.equal(rpnMinOf("12.5"), null);
  assert.equal(rpnMinOf("150"), 150);
  assert.equal(rpnAtLeast(""), null);
  const keep = rpnAtLeast(150);
  assert.equal(keep(mode("a", { severity: 10, occurrence: 3, detection: 5 })), true); // 150: at the value
  assert.equal(keep(mode("b", { rpn: 149 })), false);
  assert.equal(keep(mode("c", { severity: 10 })), false); // not fully scored: no RPN
  assert.equal(keep({ type: "fn", key: "f", ref: {}, sum: { ...blankSums(), max_rpn: 500 } }), false); // only modes match
  assert.equal(rpnLabel(150), "RPN 150 or more");
  const rows = new Map([
    ["a", mode("a", { severity: 8, occurrence: 3, detection: 8, ap: "M" })], ["b", mode("b", { severity: 10, occurrence: 2, detection: 9, ap: "H" })],
    ["c", mode("c", { severity: 10, occurrence: 2, detection: 2, ap: "L" })],
    ["f", { type: "fn", key: "f", ref: {}, sum: blankSums() }],
  ]);
  const display = { rows };
  assert.equal(rpnCount(display, 150), 2);
  assert.equal(rpnCount(display, ""), null);
  assert.deepEqual(chipCounts(display), { "ap-high": 1, "ap-medium": 1, unscored: 0, "action-open": 0 });
});

test("a score written over another is said with both, and cells copied from a sheet go across the row", () => {
  const row = { ref: { text: "Seal leaks" } };
  assert.equal(changedText(COLUMN.detection, row, 9, 3), "Detection of “Seal leaks”: 9 → 3.");
  assert.equal(changedText(COLUMN.cause, row, "Dry running", null), "Cause of “Seal leaks”: Dry running → blank.");
  assert.equal(changedText(COLUMN.action_status, { ref: {} }, "open", "done"), "Status: Open → Done.");
  assert.equal(pastedCells("7"), null); // one value: the box takes it
  assert.deepEqual(pastedCells("7\t4\t5\r\n"), { rows: 1, cells: ["7", "4", "5"] });
  assert.equal(pastedCells("7\t4\n5\t6\n").rows, 2);
});
