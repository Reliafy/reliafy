import test from "node:test";
import assert from "node:assert/strict";
import { deliveryName, deliveryState, eventsText, lastTry, missingWebhook, nextTry, secondsText, testResult, webhookState } from "./webhooks.js";

const ALL = [
  { type: "work_order.opened", label: "Work order opened" },
  { type: "work_order.closed", label: "Work order closed" },
  { type: "alarm.raised", label: "Alarm raised" },
  { type: "proposal.made", label: "Change to a task proposed" },
];
const NOW = Date.parse("2026-03-14T10:00:00Z");

test("an endpoint's state says what's happening", () => {
  assert.deepEqual(webhookState({ status: "on", failed_tries: 0 }), { tone: "success", label: "On", note: "" });
  assert.equal(webhookState({ status: "paused" }).label, "Paused");
  assert.deepEqual(webhookState({ status: "off", reason: "8 tries failed." }), { tone: "danger", label: "Off", note: "8 tries failed." });
  assert.deepEqual(webhookState({ status: "on", failed_tries: 1, next_attempt_at: "2026-03-14T10:04:30Z" }, NOW),
    { tone: "warning", label: "Trying again", note: "1 try failed, next in 5 min" });
  assert.equal(webhookState({ status: "on", failed_tries: 3 }, NOW).note, "3 tries failed");
});

test("the next try is in minutes, then hours", () => {
  assert.equal(nextTry("2026-03-14T09:59:00Z", NOW), "next any moment");
  assert.equal(nextTry("2026-03-14T11:00:00Z", NOW), "next in 60 min");
  assert.equal(nextTry("2026-03-14T16:00:00Z", NOW), "next in 6 h");
  assert.equal(nextTry(null, NOW), "");
  assert.equal(nextTry("nonsense", NOW), "");
});

test("events are named when there are one or two, and counted after", () => {
  assert.equal(eventsText(ALL.map((e) => e.type), ALL), "All events");
  assert.equal(eventsText(["alarm.raised"], ALL), "Alarm raised");
  assert.equal(eventsText(["work_order.opened", "alarm.raised"], ALL), "Work order opened and alarm raised");
  assert.equal(eventsText(["work_order.opened", "alarm.raised", "proposal.made"], ALL), "3 events");
});

test("a delivery is named by its event and record, never more", () => {
  assert.equal(deliveryName({ type: "work_order.opened", record: "#1042" }, ALL), "Work order opened #1042");
  assert.equal(deliveryName({ type: "proposal.made", record: "" }, ALL), "Change to a task proposed");
  assert.equal(deliveryName({ type: "test", test: true }, ALL), "Test");
  assert.equal(deliveryState({ status: "failed" }).label, "Not delivered");
  assert.equal(deliveryState({ status: "skipped" }).label, "Passed over");
});

test("the last try says the answer and how long, or what went wrong", () => {
  const ok = { at: "2026-03-14T10:00:00Z", status: 200, ms: 180, error: "" };
  const bad = { at: "2026-03-14T09:00:00Z", status: 500, ms: 90, error: "The address answered 500." };
  assert.equal(lastTry({ attempts: [bad, ok] }), "200 in 180 ms");
  assert.equal(lastTry({ attempts: [bad] }), "The address answered 500.");
  assert.equal(lastTry({ attempts: [] }), "");
  assert.equal(secondsText(5012), "5 s");
  assert.equal(secondsText(1450), "1.5 s");
});

test("a test says what came back", () => {
  assert.deepEqual(testResult({ delivered: true, status: 204, ms: 90 }), { tone: "info", text: "The test arrived: 204 in 90 ms." });
  assert.equal(testResult({ delivered: false, error: "Couldn't connect to the host." }).text, "The test didn't arrive. Couldn't connect to the host.");
});

test("the form says what's missing", () => {
  assert.equal(missingWebhook(" ", []), "Give the address to send to.");
  assert.equal(missingWebhook("http://a.example", ["x"]), "The address must start https://.");
  assert.equal(missingWebhook("https://a.example", []), "Pick at least one event.");
  assert.equal(missingWebhook("https://a.example", ["x"]), null);
});
