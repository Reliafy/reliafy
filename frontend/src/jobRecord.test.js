import { test } from "node:test";
import assert from "node:assert/strict";
import {
  byText, correctingMissing, correctionBody, correctionLines, endedText, followedText, lineBy, notesOf, startCorrecting,
} from "./jobRecord.js";
import { formatDate } from "./dates.js";

const day = (iso) => formatDate(iso);

test("who and when, or nothing when nobody is named", () => {
  assert.equal(byText("Sam Lee", "2026-12-25"), `Sam Lee, ${day("2026-12-25")}`);
  assert.equal(byText("Sam Lee", null), "Sam Lee");
  assert.equal(byText("", "2026-12-25"), "");
});

test("a ticked line, an answered one, and one nobody has got to", () => {
  assert.equal(lineBy({ done: true, done_by_name: "Sam Lee", done_on: "2026-12-25" }), `Sam Lee, ${day("2026-12-25")}`);
  assert.equal(lineBy({ done: true, answer: { value: 3, by_name: "Alex", on: "2026-12-24" } }), `Alex, ${day("2026-12-24")}`);
  assert.equal(lineBy({ done: false }), "");
  assert.equal(lineBy({ done: true, done_on: "2026-12-25" }), ""); // an old one, the log can't say whose
});

test("the head says who closed it, or cancelled it", () => {
  assert.equal(endedText({ status: "closed", closed: "2026-12-25", closed_by_name: "Sam Lee" }), `closed ${day("2026-12-25")} by Sam Lee`);
  assert.equal(endedText({ status: "cancelled", closed: "2026-12-25", closed_by_name: "" }), `cancelled ${day("2026-12-25")}`);
  assert.equal(endedText({ status: "open", closed: null }), "");
});

test("a note in the pieces it was written in", () => {
  assert.deepEqual(notesOf({ note_lines: [{ text: "Drip", on: null, by_name: "" }, { text: "Worn", on: "2026-12-25", by_name: "Sam Lee" }, { text: "Old", on: "2026-12-01", by_name: "" }] }),
    [{ text: "Drip", by: "" }, { text: "Worn", by: `Sam Lee, ${day("2026-12-25")}` }, { text: "Old", by: day("2026-12-01") }]);
  assert.deepEqual(notesOf({}), []);
});

test("each time a close was put right, or undone", () => {
  assert.deepEqual(correctionLines({ corrections: [
    { how: "corrected", on: "2026-12-27", by_name: "Alex Reed", reason: "The wrong box", words: ["it was repaired, not replaced"] },
    { how: "reopened", on: "2026-12-28", by_name: "", reason: "Wrong pump.", words: [] },
  ] }), [
    `Close corrected ${day("2026-12-27")} by Alex Reed: it was repaired, not replaced. Why: The wrong box.`,
    `Closed by mistake, and opened again ${day("2026-12-28")}. Why: Wrong pump.`,
  ]);
  assert.deepEqual(correctionLines({}), []);
});

const READ = {
  can: true, in_the_way: [], names: { b: "Pump B", f: "Seal worn" },
  answers: { on: "2026-12-20", notes: "Done", readings: [], actions: [
    { kind: "replace", reason: "failure", item_id: "b", failure_mode_id: "f", notes: "" }, { kind: "inspect", finding: "ok" }] },
};

test("the form opens as the job was closed", () => {
  const form = startCorrecting(READ, "corrective");
  assert.deepEqual([form.how, form.on, form.notes, form.reason], ["correct", "2026-12-20", "Done", ""]);
  const [replaced, checked] = form.actions;
  assert.deepEqual([replaced.kind, replaced.failed, replaced.kept, replaced.mode.choice], ["replace", true, { id: "b", name: "Pump B" }, "id:f"]);
  assert.equal(checked.kind, "checked"); // an inspection that found it OK, as the form that closes a job has it
  assert.equal(startCorrecting({ ...READ, can: false }, "corrective").how, "notes");
});

test("what it still needs, in the order the form asks", () => {
  const form = startCorrecting(READ, "corrective");
  assert.equal(correctingMissing({ ...form, on: "" }, READ, "", true), "Give the day it was done.");
  assert.equal(correctingMissing(form, READ, "Choose what was done", true), "Choose what was done.");
  assert.equal(correctingMissing(form, READ, "", false), "Nothing is different yet.");
  assert.equal(correctingMissing(form, READ, "", true), "Say why, for the job's history.");
  assert.equal(correctingMissing(form, READ, "", true, "Check when the certificate runs out."), "Check when the certificate runs out.");
  assert.equal(correctingMissing({ ...form, reason: "Wrong box" }, READ, "", true), null);
  assert.equal(correctingMissing({ ...form, how: "reopen", reason: "Wrong job" }, READ, "Choose what was done", false), null);
});

test("what's sent: only the notes when nothing else can change", () => {
  const form = { ...startCorrecting(READ, "corrective"), reason: " Wrong box " };
  assert.deepEqual(correctionBody(form, ["x"]), { reason: "Wrong box", on: "2026-12-20", actions: ["x"], notes: "Done" });
  assert.deepEqual(correctionBody({ ...form, how: "notes" }, ["x"]), { reason: "Wrong box", notes: "Done" });
  // Who inspected work required by law and its result go with either, only when they're different.
  const legal = [{ task_id: "t1", who: "Alex Reed", result: "failed", number: null, expires: null }];
  assert.deepEqual(correctionBody(form, ["x"], legal).legal, legal);
  assert.deepEqual(correctionBody({ ...form, how: "notes" }, ["x"], legal), { reason: "Wrong box", notes: "Done", legal });
});

test("what else changed with it", () => {
  assert.equal(followedText({ cancelled: [], left: [], items_retired: [] }), "");
  assert.equal(followedText({ cancelled: [{ number: 7 }], left: [{ number: 8 }, { number: 9 }], items_retired: [{ name: "Pump B" }] }),
    "#7 was raised from the old answer and nobody had started it, so it's cancelled. A new one is raised when the work is due. "
    + "#8 and #9 were raised from the old answer and have been worked on, so they're left as they are. Check their dates. "
    + "Pump B, recorded as fitted when it wasn't, is retired.");
});
