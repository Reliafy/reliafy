import test from "node:test";
import assert from "node:assert/strict";
import { closeReady, closeSummary, endOptions, stillOpen, withoutCheckText } from "./reportEnds.js";
import { whoDidWhat } from "./reportHandover.js";

const EARLY = "The verification says it's too early to say.";
const early = { status: "verifying", verification: { result: "unclear" }, actions: [],
  can: { close: false, reasons: [EARLY], without_check: true } };

test("the three ends say what each is for, and only one of them is for something that failed", () => {
  const [close, noFault, reject] = endOptions({ to_look_at: false });
  assert.deepEqual([close.value, noFault.value, reject.value], ["closed", "no_fault_found", "rejected"]);
  assert.match(close.body, /failed.*checked/);
  assert.match(noFault.body, /tested.*removal, not a failure/);
  assert.match(reject.body, /shouldn't be a report/);
  assert.equal(new Set([close.title, noFault.title, reject.title]).size, 3);
  assert.equal(endOptions({ to_look_at: true })[0].title, "Nothing failed, close it");
});

test("the check stays on the list of what's open until one says it worked", () => {
  assert.deepEqual(stillOpen(early), [EARLY]);
  assert.equal(closeSummary(early), "Still open: a check that it worked");
  const both = { ...early, actions: [{ status: "open" }, { status: "done" }], can: { close: false, reasons: [EARLY, "1 action"] } };
  assert.deepEqual(stillOpen(both), [EARLY, "1 action"]);
  assert.equal(closeSummary(both), "Still open: 1 action and a check that it worked");
  const done = { status: "verifying", verification: { result: "worked" }, can: { close: true } };
  assert.deepEqual(stillOpen(done), []);
  assert.equal(closeSummary(done), "Ready to close");
  assert.deepEqual(stillOpen(null), []);
});

test("closing without a check that worked needs why, and nothing else open", () => {
  assert.equal(closeReady(early, "Signed off"), false);
  assert.equal(closeReady(early, "", "  "), false);
  assert.equal(closeReady(early, "", "It's being replaced"), true);
  assert.equal(closeReady({ ...early, can: { close: false, reasons: [EARLY, "1 action"] } }, "", "It's being replaced"), false);
  assert.equal(closeReady({ can: { close: true } }), true);
  assert.equal(closeReady({ to_look_at: true, can: { close: true } }), false);
  assert.equal(closeReady({ to_look_at: true, can: { close: true } }, "A loose bolt"), true);
  assert.equal(closeReady(null), false);
});

test("who did what lists the check as open, and why there wasn't one once it's closed", () => {
  const last = (r) => whoDidWhat({ history: [], ...r }).at(-1);
  assert.equal(last(early).what, "no check that it worked yet");
  assert.equal(last({ ...early, actions: [{ status: "open" }] }).what, "1 action still open, no check that it worked yet");
  assert.equal(last({ status: "verifying", verification: { result: "worked" } }).what, "");
  const closed = { on: "2026-12-24", by: "Ana", note: "Signed off", without_check: "It's being replaced" };
  assert.equal(last({ ...early, status: "closed", closed }).what, "Signed off\nClosed without a check that worked: It's being replaced");
  assert.equal(last({ status: "closed", verification: { result: "worked" }, closed: { ...closed, without_check: undefined } }).what, "Signed off");
  assert.equal(withoutCheckText(closed), "closed without a check that worked: It's being replaced");
  assert.equal(withoutCheckText({ note: "x" }), "");
});
