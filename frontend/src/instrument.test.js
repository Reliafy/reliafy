import { afterEach, test, mock } from "node:test";
import assert from "node:assert/strict";
import { relativeTime } from "./instrument.js";
import { setWorkspaceTimeZone } from "./workspaceDate.js";

const at = (now) => mock.timers.enable({ apis: ["Date"], now: Date.parse(now) });
afterEach(() => { mock.timers.reset(); setWorkspaceTimeZone(null); });

test("under a day it's minutes and hours; from there, days are counted between the dates", () => {
  at("2027-01-20T08:52:00Z");
  assert.equal(relativeTime("2027-01-20T08:51:30Z"), "just now");
  assert.equal(relativeTime("2027-01-20T08:40:00Z"), "12 min ago");
  assert.equal(relativeTime("2027-01-19T22:52:00Z"), "10 h ago");
  assert.equal(relativeTime("2027-01-19T08:00:00Z"), "yesterday");
  assert.equal(relativeTime("2027-01-18T09:05:00Z"), "2 days ago"); // Monday morning, on Wednesday morning: under 48 hours
  assert.equal(relativeTime("2027-01-13T23:00:00Z"), "7 days ago");
  assert.equal(relativeTime("2026-12-10T10:00:00Z"), "1 mo ago");
  assert.equal(relativeTime("2025-01-10T10:00:00Z"), "2 yr ago");
  assert.equal(relativeTime("2027-01-18T09:05:00"), "2 days ago"); // no zone: UTC
  assert.equal(relativeTime(null), "—");
});

test("the dates are the workspace's", () => {
  at("2027-01-20T13:30:00Z"); // 21 Jan, 00:30 in Sydney
  assert.equal(relativeTime("2027-01-19T12:30:00Z"), "yesterday");
  setWorkspaceTimeZone("Australia/Sydney");
  assert.equal(relativeTime("2027-01-19T12:30:00Z"), "2 days ago"); // 19 Jan, 23:30 there
});
