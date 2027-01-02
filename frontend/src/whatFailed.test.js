import test from "node:test";
import assert from "node:assert/strict";
import { changesText, modesToOffer, nothingSaid, sayBlocker, sayFailedPath, sayable, startSaying, whatToSend } from "./whatFailed.js";

const pump = { id: "p", name: "Pump" }, seal = { id: "s", name: "Pump › Seal" };
const repair = { action_id: "a", places: [pump], position_id: "p", reason: null };
const swapped = { action_id: "b", places: [pump], position_id: "p", reason: "planned" };
const nothing = { action_id: null, places: [pump, seal], position_id: "p", reason: null };
const wo = {
  id: "w", actions: [{ id: "a", kind: "repair", failure_mode: { id: "m1", text: "Seal leaking" } }, { id: "b", kind: "replace", failure_mode: null }],
  what_failed: { can: [repair, swapped] },
};
const form = (about, more = {}) => ({ ...startSaying(wo, about), ...more });
const mode = (choice, typed = "") => ({ choice, typed });

test("what may be said, and of what: an action, or a job closed with nothing recorded", () => {
  assert.equal(sayable(wo, "a"), repair);
  assert.equal(sayable(wo, "c"), null);
  assert.equal(sayable(wo, undefined), null);
  assert.equal(nothingSaid(wo), null);
  assert.equal(nothingSaid({ what_failed: { can: [nothing] } }), nothing);
  assert.equal(nothingSaid({}), null); // an open job
  assert.equal(sayFailedPath("w", "a/1"), "/maintenance/work-orders/w?failed=a%2F1");
});

test("it opens on what the job says now, and a planned replacement on that it failed", () => {
  assert.deepEqual(startSaying(wo, repair), { at: "p", failed: null, mode: mode("id:m1") });
  assert.deepEqual(startSaying(wo, swapped), { at: "p", failed: true, mode: mode("") });
  assert.deepEqual(startSaying(wo, { ...nothing, position_id: null }), { at: "", failed: null, mode: mode("") });
});

test("a failure mode taken off the asset since is still there to keep, on its own asset", () => {
  const position = { failure_modes: [{ id: "m2", text: "Noisy" }] };
  assert.deepEqual(modesToOffer(position, wo, repair, "p").map((m) => m.text), ["Noisy", "Seal leaking"]);
  assert.deepEqual(modesToOffer(position, wo, repair, "s").map((m) => m.text), ["Noisy"]);
  assert.deepEqual(modesToOffer({ failure_modes: [{ id: "m1", text: "Seal leaking" }] }, wo, repair, "p").length, 1);
});

test("Save says why it's waiting", () => {
  assert.equal(sayBlocker(wo, repair, form(repair)), "It says that already.");
  assert.equal(sayBlocker(wo, repair, form(repair, { mode: mode("id:m2") })), null);
  assert.equal(sayBlocker(wo, repair, form(repair, { mode: mode("") })), null); // not known after all
  assert.equal(sayBlocker(wo, repair, form(repair, { mode: mode("new") })), "Describe the failure mode.");
  assert.equal(sayBlocker(wo, repair, form(repair, { at: "" })), "Choose which asset it was.");
  assert.equal(sayBlocker(wo, nothing, form(nothing)), "Choose the failure mode.");
  assert.equal(sayBlocker(wo, nothing, form(nothing, { at: "s" })), "Choose the failure mode.");
  assert.equal(sayBlocker(wo, swapped, form(swapped)), null); // it failed, not how
  assert.equal(sayBlocker(wo, swapped, form(swapped, { failed: false })), "It says that already.");
  assert.equal(sayBlocker(wo, { ...swapped, reason: "failure" }, form(swapped, { failed: false })), null);
  assert.equal(sayBlocker(wo, { ...swapped, reason: "failure" }, form(swapped)), "Choose the failure mode.");
});

test("what's sent", () => {
  assert.deepEqual(whatToSend(repair, form(repair, { mode: mode("id:m2") })), { action_id: "a", position_id: "p", failure_mode_id: "m2" });
  assert.deepEqual(whatToSend(repair, form(repair, { mode: mode("") })), { action_id: "a", position_id: "p", failure_mode_text: "" });
  assert.deepEqual(whatToSend(nothing, form(nothing, { at: "s", mode: mode("new", " Worn ") })), { position_id: "s", failure_mode_text: "Worn" });
  assert.deepEqual(whatToSend(swapped, form(swapped, { mode: mode("text:Worn") })), { action_id: "b", position_id: "p", reason: "failure", failure_mode_text: "Worn" });
  assert.deepEqual(whatToSend(swapped, form(swapped, { failed: false, mode: mode("id:m1") })), { action_id: "b", position_id: "p", reason: "planned" });
});

test("what it said before, who changed it and when", () => {
  const change = (was, more = {}) => ({ action_id: "a", on: "2026-10-10", by: "Ana", text: "Worn", reason: null, was, made: false, ...more });
  const said = (c) => changesText({ what_failed: { changes: [c] } }, "a", (d) => `the ${d.slice(8)}th`)[0];
  assert.equal(said(change({ text: "Noisy", reason: null })), "Changed by Ana on the 10th, from Noisy to Worn.");
  assert.equal(said(change({ text: null, reason: null }, { by: "" })), "Said on the 10th: Worn. The job was closed without it.");
  assert.equal(said(change({ text: null, reason: "planned" }, { reason: "failure" })), "Changed by Ana on the 10th, from a planned replacement to Worn.");
  assert.equal(said(change({ text: null, reason: "planned" }, { text: null, reason: "failure" })),
               "Changed by Ana on the 10th, from a planned replacement to a failure (mode not known).");
  assert.equal(said(change({ text: "Noisy", reason: "failure" }, { text: null, reason: "planned" })), "Changed by Ana on the 10th, from Noisy to a planned replacement.");
  assert.equal(said(change({ text: "Noisy", reason: null }, { text: null })), "Changed by Ana on the 10th, from Noisy to not known.");
  assert.equal(said(change({ text: null, reason: null }, { made: true })), "Said by Ana on the 10th: Worn. The job was closed with nothing recorded.");
  assert.deepEqual(changesText(wo, "a", String), []);
  assert.deepEqual(changesText({}, "a", String), []);
});
