import { test } from "node:test";
import assert from "node:assert/strict";
import {
  asksMode, closeBlocker, closePayload, draftOf, draftReady, groupLines, lineChoice, lineSaid, lineText, markBody, takenOffText,
  unanswered,
} from "./packageLines.js";

const P1 = { kind: "position", id: "p1", name: "Pump 1" };
const P2 = { kind: "position", id: "p2", name: "Pump 2" };
const LINES = [
  { task_id: "t1", name: "Clean basket", subject: P1, state: "done" },
  { task_id: "t2", name: "Check seal", subject: P2, state: "not_done", reason: "no access" },
  { task_id: "t3", name: "Grease bearing", subject: P1, state: "todo" },
  { task_id: "t4", name: "Check gauge", subject: P2, state: "problem", finding: { kind: "other", notes: "cracked glass" } },
];

test("lines group by where they are, in order", () => {
  const g = groupLines(LINES);
  assert.deepEqual(g.map((x) => x.subject.name), ["Pump 1", "Pump 2"]);
  assert.deepEqual(g[0].lines.map((l) => l.task_id), ["t1", "t3"]);
  assert.deepEqual(groupLines([{ task_id: "x", name: "x" }])[0].subject, null);
});

test("a line's choice and its words", () => {
  assert.deepEqual(LINES.map(lineChoice), ["done", "not_done", "", "problem"]);
  assert.deepEqual(LINES.map(lineText), ["", "no access", "", "cracked glass"]);
});

test("marking bodies match the backend's states", () => {
  assert.deepEqual(markBody("done"), { state: "done" });
  assert.deepEqual(markBody("not_done", " no key "), { state: "not_done", reason: "no key" });
  assert.deepEqual(markBody("problem", "leaking"), { state: "problem", finding: { kind: "other", notes: "leaking" } });
  assert.deepEqual(markBody(""), { state: "todo" });
});

test("what's unanswered, and what the Close button says", () => {
  assert.deepEqual(unanswered(LINES), ["Grease bearing"]);
  // The same task on two pumps says which is left.
  const both = [P1, P2].map((subject, i) => ({ task_id: `g${i}`, name: "Grease bearing", subject, state: "todo" }));
  assert.deepEqual(unanswered(both), ["Grease bearing on Pump 1", "Grease bearing on Pump 2"]);
  assert.deepEqual(unanswered([{ ...both[0], state: "done" }, both[1]]), ["Grease bearing on Pump 2"]);
  assert.equal(closeBlocker(LINES), "Answer 1 more line to close");
  assert.equal(closeBlocker([...LINES, { task_id: "t5", name: "x", state: "todo" }]), "Answer 2 more lines to close");
  assert.equal(closeBlocker(LINES.filter((l) => l.state !== "todo")), null);
  assert.equal(closeBlocker([]), null);
});

test("the close payload lists each line not done with its reason", () => {
  const body = closePayload({ actions: [], on: "2026-11-10", notes: "n", readings: [], lines: LINES });
  assert.deepEqual(body, {
    actions: [], on: "2026-11-10", notes: "n", readings: [],
    not_done: [{ task_id: "t2", reason: "no access" }],
  });
  // Not a package's work order: no not_done.
  assert.equal("not_done" in closePayload({ actions: [{ kind: "repair" }], on: "2026-11-10" }), false);
});

test("a problem found failed or degraded is an inspection's finding, with its failure mode", () => {
  assert.deepEqual(markBody("problem", " dripping ", { found: "found_failed", mode: { choice: "id:m1", typed: "" } }),
    { state: "problem", finding: { kind: "inspect", finding: "found_failed", failure_mode_id: "m1", notes: "dripping" } });
  assert.deepEqual(markBody("problem", "", { found: "degraded", mode: { choice: "new", typed: "Seal hard" } }),
    { state: "problem", finding: { kind: "inspect", finding: "degraded", failure_mode_text: "Seal hard", notes: "" } });
  assert.deepEqual(markBody("problem", "stiff", { found: "degraded", mode: null }),
    { state: "problem", finding: { kind: "inspect", finding: "degraded", notes: "stiff" } });
  // Something else: only noted, as before, whatever mode was picked first.
  assert.deepEqual(markBody("problem", "no label", { found: "other", mode: { choice: "id:m1" } }),
    { state: "problem", finding: { kind: "other", notes: "no label" } });
});

test("a problem needs what it was, and words unless its failure mode says it", () => {
  const d = (more) => ({ choice: "problem", text: "", found: "", mode: null, ...more });
  assert.equal(draftReady(d({ text: "leaking" })), false); // what was it?
  assert.equal(draftReady(d({ text: "leaking", found: "found_failed" })), true);
  assert.equal(draftReady(d({ found: "found_failed" })), false);
  assert.equal(draftReady(d({ found: "found_failed", mode: { choice: "id:m1" } })), true);
  assert.equal(draftReady(d({ found: "found_failed", mode: { choice: "new", typed: " " }, text: "x" })), false);
  assert.equal(draftReady(d({ found: "other", mode: { choice: "id:m1" } })), false);
  assert.equal(draftReady({ choice: "not_done", text: "" }), false);
  assert.equal(draftReady({ choice: "not_done", text: "no key" }), true);
});

test("a saved answer reads back, and starts the form again as it was", () => {
  const modes = [{ id: "m1", text: "Seal leaks" }];
  const failed = { state: "problem", failure_modes: modes, finding: { kind: "inspect", finding: "found_failed", failure_mode_id: "m1", notes: "dripping" } };
  assert.equal(lineSaid(failed), "Found failed: Seal leaks. dripping");
  assert.deepEqual(draftOf(failed, "problem"), { choice: "problem", text: "dripping", found: "found_failed", mode: { choice: "id:m1", typed: "" } });
  assert.equal(lineSaid({ state: "problem", finding: { kind: "inspect", finding: "degraded", failure_mode_text: "Seal hard" } }), "Degraded: Seal hard");
  assert.equal(lineSaid({ state: "problem", finding: { kind: "inspect", finding: "degraded" } }), "Degraded");
  // Saved before there was a choice of finding: the note alone, and it starts as something else.
  assert.deepEqual(LINES.map(lineSaid), ["", "Not done: no access", "", "Problem: cracked glass"]);
  assert.deepEqual(draftOf(LINES[3], "problem"), { choice: "problem", text: "cracked glass", found: "other", mode: null });
  // Saved another way as a repair: its words stay, and what it was is asked.
  assert.equal(draftOf({ state: "problem", finding: { kind: "repair", notes: "patched" } }, "problem").found, "");
  // Another choice starts blank.
  assert.deepEqual(draftOf(failed, "not_done"), { choice: "not_done", text: "", found: "", mode: null });
  assert.equal(draftOf(LINES[1], "not_done").text, "no access");
});

test("a problem starts on the failure mode its task is for", () => {
  const line = { state: "todo", failure_modes: [{ id: "m1", text: "Seal leaks" }, { id: "m2", text: "Seizes" }], failure_mode_id: "m1" };
  assert.deepEqual(draftOf(line, "problem").mode, { choice: "id:m1", typed: "" });
  assert.equal(draftOf(line, "not_done").mode, null);
  assert.equal(draftOf({ ...line, failure_mode_id: undefined }, "problem").mode, null); // for none of them, or for several
  // Put to "Not known" and saved: that's kept, not started again on the task's.
  assert.equal(draftOf({ ...line, state: "problem", finding: { kind: "inspect", finding: "degraded" } }, "problem").mode, null);
});

test("a failure mode is asked only for a finding at a position", () => {
  assert.equal(asksMode({ failure_modes: [] }, "found_failed"), true);
  assert.equal(asksMode({ failure_modes: [] }, "other"), false);
  assert.equal(asksMode({}, "found_failed"), false); // a line on a place
});

test("a line taken off says when and why", () => {
  assert.equal(takenOffText({ name: "Change the oil", on: "2026-12-23", reason: "The plan changed" }), "Change the oil was taken off on 23 Dec 2026: the plan changed.");
  assert.equal(takenOffText({ name: "Change the oil", on: "2026-12-23", reason: "" }), "Change the oil was taken off on 23 Dec 2026.");
});

test("a problem can say why it failed, and reads back with it", () => {
  assert.deepEqual(markBody("problem", "worn", { found: "found_failed", mode: null, cause: "wear" }),
    { state: "problem", finding: { kind: "inspect", finding: "found_failed", cause: "wear", notes: "worn" } });
  // Something else (a missing label) didn't fail, so it has no cause.
  assert.equal(markBody("problem", "no label", { found: "other", cause: "wear" }).finding.cause, undefined);
  const line = { state: "problem", finding: { kind: "inspect", finding: "found_failed", cause: "wear", notes: "worn" } };
  assert.equal(draftOf(line, "problem").cause, "wear");
  assert.equal(lineSaid(line), "Found failed: worn. Cause: wear");
});
