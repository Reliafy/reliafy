import { test } from "node:test";
import assert from "node:assert/strict";
import { NO_ANSWER, PRO_ADDS, accessFrom, doorOf, keptText, viewOnlyText } from "./maintenanceAccess.js";

const PRO = { allowed: true, tree: true, graph: true, edit: true, edit_tree: true, keep_reports: true, code: null, why: null, pro: false, work_orders: true };
const FREE = { ...PRO, allowed: false, graph: false, edit: false, keep_reports: false, pro: true, code: "pro_required", why: "Tasks need Pro." };
const MEMBER = { ...PRO, edit: false, edit_tree: false, keep_reports: false, code: "member_pro_required", why: "Editing needs your own Pro subscription." };
const ENDED = { ...PRO, edit: false, code: "maintenance_ended", why: "Your Pro plan has ended. Everything is kept." };

test("Pro opens everything and nothing is view only", () => {
  const a = accessFrom(PRO);
  assert.equal(doorOf(a), "open");
  assert.equal(viewOnlyText(a), null);
  assert.equal(viewOnlyText(a, null, { tree: true }), null);
  assert.equal(a.workOrders, true);
});

test("before the first answer nothing is opened and nothing is said to be closed", () => {
  assert.equal(doorOf(NO_ANSWER), "wait");
  assert.equal(viewOnlyText(NO_ANSWER), null);
  assert.equal(doorOf({ ...accessFrom(FREE), loaded: false }), "wait");
});

test("a Free account gets what Pro adds, and its tree isn't view only", () => {
  const a = accessFrom(FREE);
  assert.equal(doorOf(a), "pro");
  assert.equal(viewOnlyText(a, null, { tree: true }), null);
  assert.equal(viewOnlyText(a), null); // the pages Pro would open show the prompt instead
  assert.match(PRO_ADDS, /work orders/);
});

test("closed with nothing to buy (the setting off) is left to the page, which says what the server says", () => {
  assert.equal(doorOf(accessFrom({ allowed: false, tree: true, edit_tree: true })), "open");
});

test("a member who may only view is told why, on the tree too", () => {
  const a = accessFrom(MEMBER);
  assert.equal(doorOf(a), "open");
  assert.equal(viewOnlyText(a), MEMBER.why);
  assert.equal(viewOnlyText(a, null, { tree: true }), MEMBER.why);
});

test("after a plan ends the rest is view only and the tree still changes", () => {
  const a = accessFrom(ENDED);
  assert.equal(doorOf(a), "open");
  assert.match(viewOnlyText(a), /^View only: your Pro plan has ended\.$/);
  assert.equal(viewOnlyText(a, null, { tree: true }), null);
});

test("a field report can still be kept or deleted after a person's own plan ends, and not by a viewer", () => {
  const keep = { keepReports: true };
  assert.equal(viewOnlyText(accessFrom(PRO), null, keep), null);
  assert.equal(viewOnlyText(accessFrom(ENDED), null, keep), null);
  assert.equal(viewOnlyText(accessFrom(MEMBER), null, keep), MEMBER.why);
  const frozen = { id: "t1", name: "Ops", role: "owner", frozen: true };
  assert.ok(viewOnlyText(accessFrom(ENDED), frozen, keep));
  // An answer without it says what `edit` says.
  assert.equal(viewOnlyText(accessFrom({ allowed: true, tree: true }), null, keep), null);
  assert.ok(viewOnlyText(accessFrom({ ...ENDED, keep_reports: undefined }), null, keep));
});

test("somebody who may only read can still report a problem, where the answer says so", () => {
  assert.equal(accessFrom({ ...MEMBER, report: true }).report, true);
  assert.equal(accessFrom({ ...ENDED, report: false }).report, false);
  assert.equal(accessFrom({ ...FREE, report: true }).report, false); // not open to them at all
  // An answer without it says what `edit` says.
  assert.equal(accessFrom(PRO).report, true);
  assert.equal(accessFrom(MEMBER).report, false);
});

test("a frozen team says so in the words of its chip", () => {
  const team = { id: "t1", name: "Ops", role: "member", frozen: true };
  const a = accessFrom({ ...MEMBER, code: "team_frozen", why: "The owner's Pro plan has ended." });
  assert.ok(viewOnlyText(a, team));
  assert.ok(viewOnlyText(a, team, { tree: true }));
});

test("an answer that says only allowed and tree closes nothing it doesn't mention", () => {
  const a = accessFrom({ allowed: true, tree: true });
  assert.equal(viewOnlyText(a), null);
  assert.equal(a.workOrders, true);
  assert.equal(accessFrom(null).allowed, false);
  assert.equal(accessFrom({ ...PRO, work_orders: false }).workOrders, false);
});

test("work orders kept while they're off are counted", () => {
  assert.match(keptText(1), /^1 open work order is kept/);
  assert.match(keptText(4), /^4 open work orders are kept/);
});
