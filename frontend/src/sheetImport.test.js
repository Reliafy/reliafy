import test from "node:test";
import assert from "node:assert/strict";
import {
  KINDS, codesToExplain, changesSomething, doneText, fittingProfile, kindOf, kindsShown, mappingOf, notReady, plainMeaning, rowsText, startFrom, unexplained,
  unlisted, unsettledDate,
} from "./sheetImport.js";

const FIELDS = [
  { name: "position", label: "Position", type: "text" },
  { name: "position_id", label: "Position ID", type: "text" },
  { name: "item", label: "Item", type: "text" },
  { name: "fitted", label: "Fitted", type: "date" },
  { name: "removed", label: "Removed", type: "date" },
  { name: "failed", label: "Failed", type: "choice", answers: { yes: "It failed", no: "It didn't fail" },
    words: { yes: ["yes", "y", "failed"], no: ["no", "planned"] } },
];
const heading = (name, codes = null, more = {}) => ({ name, samples: [], filled: 3, codes, two_ways: null, settles: null, ...more });
const sheet = (more = {}) => ({
  kind: "history", fields: FIELDS, needs: ["position", "position_id"], rows: 3,
  headings: [heading("Functional Loc."), heading("Equipment"), heading("Start-up date"), heading("Date removed"),
    heading("Damage code", [{ code: "B01", count: 2 }, { code: "PM02", count: 1 }])],
  columns: { position: "Functional Loc.", item: "Equipment", fitted: "Start-up date", failed: "Damage code" },
  profiles: [], ...more,
});

test("four kinds of sheet, and no work orders with work management off", () => {
  assert.deepEqual(kindsShown().map((k) => k.id), ["history", "work_orders", "parts", "plan"]);
  assert.deepEqual(kindsShown(false).map((k) => k.id), ["history", "parts", "plan"]);
  assert.equal(kindOf("plan").label, "Maintenance plan");
  assert.equal(kindOf("nonsense").id, "history");
  for (const k of KINDS) assert.match(k.row, /^One row for each /);
});

test("a kind's other columns are asked for by name too", () => {
  const plan = sheet({ needs: ["position"], also_needs: ["fitted", "removed"] });
  const form = { columns: { position: "Functional Loc." }, values: {}, dateFormat: "auto" };
  assert.equal(notReady(plan, form), "Say which column is “Fitted” and which is “Removed”.");
  form.columns = { ...form.columns, fitted: "Start-up date", removed: "Date removed" };
  assert.equal(notReady(plan, form), "");
});

test("a work order sheet needs a closing date or a status, and is told apart by either", () => {
  const orders = sheet({ needs: ["position"], one_of: ["fitted", "removed"] });
  const form = { columns: { position: "Functional Loc." }, values: {}, dateFormat: "auto" };
  assert.equal(notReady(orders, form), "Say which column is “Fitted” or “Removed”.");
  assert.equal(notReady(orders, { ...form, columns: { ...form.columns, removed: "Date removed" } }), "");
  assert.equal(kindOf("work_orders").label, "Work orders");
});

test("the form starts from the suggestion, or from a saved mapping laid over the sheet", () => {
  assert.deepEqual(startFrom(sheet()), { columns: sheet().columns, values: {}, dateFormat: "auto" });
  const saved = {
    columns: { position: "functional loc", item: "", failed: "Damage code", removed: "Gone" },
    values: { failed: { B01: "yes" } }, date_format: "day_first",
  };
  const form = startFrom(sheet(), saved);
  assert.equal(form.columns.position, "Functional Loc."); // found whatever the case and dots
  assert.equal(form.columns.item, ""); // left unread stays unread
  assert.equal(form.columns.removed, ""); // a column this sheet hasn't got
  assert.equal(form.columns.fitted, "Start-up date"); // not named by the mapping: the suggestion
  assert.deepEqual(form.values, { failed: { B01: "yes" } });
  form.values.failed.B01 = "no";
  assert.equal(saved.values.failed.B01, "yes"); // the saved one isn't written on
});

test("the one saved mapping that fits the sheet is picked", () => {
  const a = { id: "a", fits: true }, b = { id: "b", fits: false };
  assert.equal(fittingProfile(sheet({ profiles: [a, b] })), a);
  assert.equal(fittingProfile(sheet({ profiles: [a, { id: "c", fits: true }] })), null);
  assert.equal(fittingProfile(sheet()), null);
});

test("every field is sent, so one left at none isn't read by its usual name", () => {
  const sent = mappingOf(sheet(), { columns: { position: "Functional Loc.", failed: "" }, values: { failed: { B01: "yes" } }, dateFormat: "auto" });
  assert.deepEqual(Object.keys(sent.columns), FIELDS.map((f) => f.name));
  assert.equal(sent.columns.item, "");
  assert.deepEqual(sent.values, {}); // the codes of a column that isn't read
  const with_ = mappingOf(sheet(), { columns: sheet().columns, values: { failed: { B01: "yes", PM02: "" } }, dateFormat: "day_first" });
  assert.deepEqual(with_.values, { failed: { B01: "yes" } });
});

test("codes are asked about until each means something, or any other code does", () => {
  const form = startFrom(sheet());
  let groups = codesToExplain(sheet(), form);
  assert.equal(groups.length, 1);
  assert.equal(groups[0].heading, "Damage code");
  assert.equal(unexplained(groups), 2);
  assert.equal(notReady(sheet(), form), "Say what 2 codes mean.");
  form.values = { failed: { b01: "yes" } };
  groups = codesToExplain(sheet(), form);
  assert.equal(unexplained(groups), 1);
  form.values = { failed: { B01: "yes", "*": "no" } };
  assert.equal(unexplained(codesToExplain(sheet(), form)), 0);
  assert.equal(notReady(sheet(), form), "");
});

test("a column that says yes and no isn't asked about", () => {
  assert.equal(plainMeaning(FIELDS[5], "Yes"), "yes");
  assert.equal(plainMeaning(FIELDS[5], "B01"), "");
  const s = sheet({ headings: [heading("Functional Loc."), heading("Damage code", [{ code: "Yes", count: 1 }, { code: "no", count: 2 }])] });
  assert.deepEqual(codesToExplain(s, startFrom(s)), []);
});

test("a column with too many codes to list needs a meaning for any other", () => {
  const s = sheet({ headings: [heading("Functional Loc."), heading("Damage code", null)] });
  const form = { columns: { position: "Functional Loc.", failed: "Damage code" }, values: {}, dateFormat: "auto" };
  const [group] = codesToExplain(s, form);
  assert.ok(group.more);
  assert.equal(unexplained([group]), 1);
  form.values = { failed: { "*": "no" } };
  assert.equal(unexplained(codesToExplain(s, form)), 0);
});

test("a date that could be two days is asked about, unless the sheet settles it", () => {
  const two = heading("Start-up date", null, { two_ways: "03/04/2021" });
  const s = sheet({ headings: [heading("Functional Loc."), two, heading("Date removed", null, { settles: "day_first" })] });
  const form = { columns: { position: "Functional Loc.", fitted: "Start-up date" }, values: {}, dateFormat: "auto" };
  assert.equal(unsettledDate(s, form), "03/04/2021");
  assert.match(notReady(s, form), /which way round/);
  assert.equal(unsettledDate(s, { ...form, columns: { ...form.columns, removed: "Date removed" } }), null);
  assert.equal(unsettledDate(s, { ...form, dateFormat: "month_first" }), null);
});

test("what's missing is said in words", () => {
  assert.equal(notReady(null, null), "Choose the file to import.");
  const form = { columns: { item: "Equipment" }, values: {}, dateFormat: "auto" };
  assert.equal(notReady(sheet(), form), "Say which column is “Position” or “Position ID”.");
  assert.equal(notReady(sheet(), { ...form, columns: { position: "Equipment", item: "Equipment" } }), "“Equipment” is used for two fields. Keep one.");
});

test("rows, counts and what it came to", () => {
  assert.equal(rowsText([]), "The sheet");
  assert.equal(rowsText([4]), "Row\u00a04");
  assert.equal(rowsText([3, 9, 14]), "Rows 3, 9 and 14");
  assert.equal(rowsText([1, 2, 3, 4, 5, 6, 1207]), "Rows 1, 2, 3, 4, 5 and 2 more");
  assert.equal(unlisted([{ rows: [1, 2] }, { rows: [] }], 10), 7);
  assert.equal(changesSomething({ new: 0, ids_added: 0 }), false);
  assert.equal(changesSomething({ new: 0, ids_added: 2 }), true);
  // Nothing new, and a job here takes its old number, or is closed as the sheet says.
  assert.equal(changesSomething({ new: 0, matched: 1, closed_here: 0 }), true);
  assert.equal(changesSomething({ new: 0, matched: 0, closed_here: 1 }), true);
  assert.equal(doneText({ summary: "3 new rows, 0 already here." }), "Imported. 3 new rows, 0 already here.");
});
