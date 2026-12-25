import { test } from "node:test";
import assert from "node:assert/strict";
import {
  NO_ANSWERS, againOf, askedOf, blanksOf, certificateText, expiresProblem, fillBody, fillLabel, lateWords, lawText, legalBlocker, legalBody, legalMarks, legalName,
  legalPutRight, legalRowLinks, legalSentence, legalTaskPath, missingTexts, oneLaw, notSaidText, resultChips, setOwn, setResult, showOf, showOptions, startAnswers,
  waitsWords, withBlanks, withOwn,
} from "./legalWork.js";

const CRANE = { task_id: "t1", name: "Annual inspection", law: "Lifting Regulations 2006", on: { kind: "position", id: "p1", name: "Crane 1" }, again: false };
const HOIST = { ...CRANE, task_id: "t2", on: { kind: "position", id: "p2", name: "Hoist 2" } };
const VESSEL = { task_id: "t3", name: "Pressure vessel inspection", law: "", on: { kind: "item", id: "i1", name: "V-9" }, again: false };
const words = (over = {}) => ({ ...NO_ANSWERS, who: "Harbour Cranes", ...over });

test("a job asks about its own work required by law, and what's ticked as done too", () => {
  assert.deepEqual(askedOf({}).length, 0);
  assert.deepEqual(askedOf({ legal: [CRANE] }).map((r) => r.task_id), ["t1"]);
  const also = [{ id: "t3", name: "Pressure vessel inspection", by_law: true, law: "", subject: VESSEL.on }, { id: "t4", name: "Grease" }];
  assert.deepEqual(askedOf({ legal: [CRANE] }, also).map((r) => r.task_id), ["t1", "t3"]);
  // Ticked and its own as well: once.
  assert.deepEqual(askedOf({ legal: [CRANE] }, [{ id: "t1", name: "Annual inspection", by_law: true }]).map((r) => r.task_id), ["t1"]);
});

test("a package's visit asks only about the lines that were done", () => {
  const wo = { package: { id: "k" }, legal: [CRANE, HOIST, VESSEL],
    lines: [{ task_id: "t1", state: "done" }, { task_id: "t2", state: "not_done", reason: "No access" }, { task_id: "t3", state: "problem" }] };
  assert.deepEqual(askedOf(wo).map((r) => r.task_id), ["t1", "t3"]);
  assert.deepEqual(askedOf({ ...wo, lines: wo.lines.map((l) => ({ ...l, state: "todo" })) }), []);
});

test("one that failed on the job before is offered, not asked for", () => {
  const wo = { legal: [{ ...CRANE, again: true }] };
  assert.deepEqual(askedOf(wo), []);
  assert.deepEqual(againOf(wo).map((r) => r.task_id), ["t1"]);
});

test("two tasks of the same name say what they're on", () => {
  assert.equal(legalName(HOIST, [CRANE, HOIST, VESSEL]), "Annual inspection on Hoist 2");
  assert.equal(legalName(VESSEL, [CRANE, HOIST, VESSEL]), "Pressure vessel inspection");
});

test("the law is said once when it's the same for all", () => {
  assert.equal(oneLaw([CRANE, HOIST]), "Lifting Regulations 2006");
  assert.equal(oneLaw([CRANE, VESSEL]), "");
  assert.equal(oneLaw([]), "");
});

test("who and the result are needed; the certificate never is", () => {
  assert.equal(legalBlocker([], NO_ANSWERS), null);
  assert.equal(legalBlocker([CRANE], NO_ANSWERS), "Say who inspected it");
  assert.equal(legalBlocker([CRANE], words({ who: "  " })), "Say who inspected it");
  assert.equal(legalBlocker([CRANE], words()), "Choose the result");
  assert.equal(legalBlocker([CRANE], setResult(words(), "t1", "passed")), null);
  assert.equal(legalBlocker([CRANE, HOIST, VESSEL], words()), "Choose 3 more results");
  const two = setResult(setResult(words(), "t1", "passed"), "t3", "failed");
  assert.equal(legalBlocker([CRANE, HOIST, VESSEL], two), "Choose the result: Annual inspection on Hoist 2");
  const own = withOwn(setResult(two, "t2", "passed"), "t2", true);
  assert.equal(legalBlocker([CRANE, HOIST, VESSEL], setOwn(own, "t2", { who: "" })), "Say who inspected it: Annual inspection on Hoist 2");
  assert.equal(legalBlocker([CRANE, HOIST, VESSEL], own), null);
});

test("a certificate can't run out before the work was done", () => {
  assert.equal(expiresProblem("2027-01-01", "2026-12-25"), "");
  assert.equal(expiresProblem("", "2026-12-25"), "");
  assert.equal(expiresProblem("2026-12-01", "2026-12-25"), "That's before the work was done (25 Dec 2026). Check the two days.");
  const form = setResult(words({ expires: "2026-12-01" }), "t1", "passed");
  assert.equal(legalBlocker([CRANE], form, "2026-12-25"), "Check when the certificate runs out");
});

test("one inspector and certificate go on every task, with its own result", () => {
  let form = words({ number: " C-104 ", expires: "2027-12-25" });
  form = setResult(setResult(form, "t1", "passed"), "t2", "failed");
  assert.deepEqual(legalBody([CRANE, HOIST], form), [
    { task_id: "t1", who: "Harbour Cranes", result: "passed", number: "C-104", expires: "2027-12-25" },
    { task_id: "t2", who: "Harbour Cranes", result: "failed", number: "C-104", expires: "2027-12-25" }]);
  // One with another inspector: its own, starting from the shared ones.
  form = setOwn(withOwn(form, "t2", true), "t2", { who: "Alex Reed", number: "" });
  assert.deepEqual(legalBody([CRANE, HOIST], form)[1], { task_id: "t2", who: "Alex Reed", result: "failed", expires: "2027-12-25" });
  assert.equal(legalBody([CRANE, HOIST], withOwn(form, "t2", false))[1].who, "Harbour Cranes");
  assert.deepEqual(legalBody([CRANE], NO_ANSWERS), []);
});

test("putting a close right starts from what was said, and sends it only when something is different", () => {
  const said = { ...CRANE, who: "Harbour Cranes", result: "passed", number: "C-1", expires: null };
  const start = startAnswers([said]);
  assert.equal(start.who, "Harbour Cranes");
  assert.equal(legalPutRight([said], start), null);
  assert.deepEqual(legalPutRight([said], { ...start, number: "" }), [{ task_id: "t1", who: "Harbour Cranes", result: "passed", number: null, expires: null }]);
  // Two that say different things each keep their own.
  const other = { ...HOIST, who: "Alex Reed", result: "failed" };
  const both = startAnswers([said, other]);
  assert.equal(both.own.t2.who, "Alex Reed");
  assert.equal(legalPutRight([said, other], both), null);
  assert.equal(legalPutRight([said, other], setResult(both, "t2", "passed"))[1].result, "passed");
});

test("a closed job is given only what it doesn't say", () => {
  const who = { ...CRANE, who: "Harbour Cranes", result: "passed", missing: ["proof"] };
  const none = { ...VESSEL, missing: ["who", "result", "proof"] };
  assert.deepEqual(blanksOf(who), ["number", "expires"]);
  assert.deepEqual(withBlanks([who, { ...who, number: "1", expires: "2027-01-01" }]), [who]);
  assert.deepEqual(fillBody([who, none], words({ who: "Alex Reed", number: "C-9" })), [
    { task_id: "t1", number: "C-9" }, { task_id: "t3", who: "Alex Reed", number: "C-9" }]);
  assert.deepEqual(fillBody([who], NO_ANSWERS), []);
  assert.equal(fillLabel([who]), "Add certificate details…");
  assert.equal(fillLabel([who, none]), "Add what's missing…");
  assert.equal(fillLabel([{ ...who, number: "1", expires: "2027-01-01", missing: [] }]), null);
});

test("what's missing and the certificate, in words", () => {
  assert.equal(notSaidText(["who", "result", "proof"]), "Not said: who inspected it and the result");
  assert.equal(notSaidText(["proof"]), "");
  assert.deepEqual(missingTexts(["result", "proof"]), ["Not said: the result", "No proof yet"]);
  assert.equal(certificateText({ number: "C-1", expires: "2027-03-03" }), "Certificate C-1, runs out on 3 Mar 2027");
  assert.equal(certificateText({ expires: "2026-03-03", expired: true }), "Certificate ran out on 3 Mar 2026");
  assert.equal(certificateText({}), "");
  assert.equal(lawText("Lifting Regulations 2006"), "Required by law: Lifting Regulations 2006");
  assert.equal(lawText(""), "Required by law");
});

test("a job's marks: that a law requires it, then what an auditor asks about first", () => {
  assert.deepEqual(legalMarks({ status: "open" }), []);
  assert.deepEqual(legalMarks({ status: "open", by_law: true, legal: [{ ...CRANE, missing: [] }] }).map((m) => m.label), ["Required by law"]);
  const closed = { status: "closed", legal: [{ ...CRANE, result: "failed", missing: ["proof"] }] };
  assert.deepEqual(legalMarks(closed), [{ label: "Required by law" }, { label: "Failed", tone: "danger" }, { label: "No proof yet", tone: "warning" }]);
  assert.deepEqual(legalMarks({ status: "closed", legal: [{ ...CRANE, missing: ["who", "result"] }] }).map((m) => m.label), ["Required by law", "Something missing"]);
});

test("the list's line and its filter", () => {
  const counts = { all: 12, overdue: 2, failed: 1, missing: 3, run_out: 1 };
  assert.equal(legalSentence(counts), "12 tasks are required by law: 2 overdue, 1 failed, 3 with something missing and 1 certificate run out.");
  assert.equal(legalSentence({ all: 1, overdue: 0, failed: 0, missing: 0, run_out: 0 }), "1 task is required by law. None is overdue, failed or missing anything.");
  assert.equal(legalSentence({ all: 0 }), "");
  assert.deepEqual(showOptions(counts).map((o) => o.label), ["Everything", "Overdue (2)", "Failed (1)", "Something missing (3)", "Certificate run out (1)"]);
  assert.equal(showOf("failed"), "failed");
  assert.equal(showOf("nonsense"), "");
});

test("a row: where its task is, how late, its result, and the jobs behind it", () => {
  const row = { task_id: "t1", on: CRANE.on, overdue: true, days_late: 12, waits: null, failed: { on: "2026-10-01", work_order: { id: "w1", number: 1 } },
    last: { work_order: { id: "w2", number: 2 }, result: null }, open_work_order: { id: "w3", number: 3 } };
  assert.match(legalTaskPath(row), /sel=p1/);
  assert.match(legalTaskPath(row), /mtask=t1/);
  assert.equal(legalTaskPath({ task_id: "t3", on: VESSEL.on }), "/asset-register/items/i1");
  assert.equal(lateWords(row), "12 days overdue");
  assert.equal(lateWords({ overdue: false }), "");
  assert.equal(waitsWords({ waits: "event" }), "When its event happens");
  // Closed since with no result: it's still the one that failed.
  assert.deepEqual(resultChips(row).map((c) => [c.label, c.tone]), [["Failed 1 Oct 2026", "danger"]]);
  assert.deepEqual(resultChips({ last: { result: "conditions" } }).map((c) => c.label), ["Passed with conditions"]);
  assert.deepEqual(resultChips({ last: null, failed: null }), []);
  assert.deepEqual(legalRowLinks(row).map((x) => x.label), ["Open the last job #2", "Open the job that failed #1", "Open work order #3"]);
  assert.deepEqual(legalRowLinks({ last: null, failed: null, open_work_order: null }), []);
});
