// Handing a team to another member: what each person is told first, and the top bar's chip.
import test from "node:test";
import assert from "node:assert/strict";
import { normaliseConfirm } from "./confirm.js";
import { makeOwnerItem, offerConfirm, offerWaiting, readOnlyUntil, waitingChip } from "./teamOffers.js";

const team = { id: "t1", name: "North quarry" };
const said = (c) => [c.title, c.body, ...c.lines, c.warning || ""].join("\n");

test("before the offer goes out, the owner reads who, that they have to accept, and what stays", () => {
  const c = normaliseConfirm(offerConfirm(team, { uid: "b", name: "Mia", can_edit: true }));
  assert.equal(c.title, "Make Mia the owner?");
  assert.match(c.body, /Mia has to accept first.*still the owner of North quarry.*take the offer back/);
  assert.match(said(c), /You stay in the team as a member/);
  assert.match(said(c), /Everything in the team stays where it is/);
  assert.equal(c.destructive, false);
  // No name on their profile: the address.
  assert.match(offerConfirm(team, { email: "mia@example.org" }).title, /mia@example\.org/);
});

test("the read-only line is there only when the member has no Pro", () => {
  const line = "This team will be read-only until Mia has Pro.";
  assert.equal(offerConfirm(team, { name: "Mia", can_edit: false }).warning, line);
  assert.equal(normaliseConfirm(offerConfirm(team, { name: "Mia", can_edit: true })).warning, undefined);
  assert.equal(readOnlyUntil("you"), "This team will be read-only until you have Pro.");
  const waiting = { to_name: "Mia", read_only: true };
  assert.match(offerWaiting(waiting), /If they accept, this team will be read-only until Mia has Pro\.$/);
  assert.doesNotMatch(offerWaiting({ ...waiting, read_only: false }), /read-only|Pro/);
});

test("with no plans (self-hosted), Pro isn't mentioned", () => {
  assert.doesNotMatch(said(offerConfirm(team, { name: "Mia", can_edit: true }, { billing: false })), /Pro\b/);
  assert.match(said(offerConfirm(team, { name: "Mia", can_edit: true })), /edit with your own Pro plan/);
});

test("one offer at a time: Make owner… is greyed, with why, while one waits", () => {
  const go = () => {};
  assert.deepEqual(makeOwnerItem(team, { uid: "b" }, go), { id: "make-owner", label: "Make owner…", onSelect: go });
  const waiting = { ...team, offer: { to: "b", to_name: "Mia" } };
  const asked = makeOwnerItem(waiting, { uid: "b" }, go);
  assert.ok(asked.disabled && /haven't answered/.test(asked.reason));
  assert.match(makeOwnerItem(waiting, { uid: "c" }, go).reason, /^Mia has been asked/);
});

test("the top bar's chip counts invitations and offers", () => {
  const invite = { team_id: "t1", team_name: "North quarry" };
  const offer = { team_id: "t2", team_name: "South quarry", offered_by: "Sam" };
  assert.equal(waitingChip([], []), null);
  assert.equal(waitingChip([invite], []).label, "Team invitation");
  assert.equal(waitingChip([invite, invite]).label, "2 team invitations");
  assert.equal(waitingChip([], [offer]).label, "Team offer");
  assert.match(waitingChip([], [offer]).title, /^Sam asks you to be the owner of South quarry/);
  assert.equal(waitingChip([], [offer, offer]).label, "2 team offers");
  assert.equal(waitingChip([invite], [offer]).label, "2 team requests");
});
