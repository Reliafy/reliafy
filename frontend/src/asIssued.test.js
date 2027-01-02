import { afterEach, beforeEach, test } from "node:test";
import assert from "node:assert/strict";
import { asIssued, showAsIssued } from "./asIssued.js";
import { formatDate } from "./dates.js";
import { formatCost, setWorkspaceCurrency, workspaceCurrency } from "./money.js";
import { setWorkspaceTimeZone, workspaceTimeZone, workspaceToday } from "./workspaceDate.js";

const at = (pathname, search = "") => { globalThis.window = { ...globalThis.window, location: { pathname, search } }; };
const had = globalThis.window;
beforeEach(() => { at("/reports", "?open=r1&issue=i1"); setWorkspaceCurrency("$"); setWorkspaceTimeZone("Asia/Tokyo"); });
afterEach(() => { showAsIssued(null); setWorkspaceCurrency("$"); setWorkspaceTimeZone(null); globalThis.window = had; });

test("an open issue is read on its own day, in its own currency and time zone", () => {
  showAsIssued({ today: "2024-03-01", time_zone: "UTC", currency: "€" });
  assert.equal(workspaceToday(), "2024-03-01");
  assert.equal(workspaceCurrency(), "€");
  assert.equal(formatCost(1200), formatCost(1200, "€"));
  assert.equal(workspaceTimeZone(), "UTC");
  // 23:30 in UTC is the next day in Tokyo: the day the issue showed.
  assert.equal(formatDate("2024-02-28T23:30:00Z"), "28 Feb 2024");
  // Asked about a moment, it answers about that moment.
  assert.equal(workspaceToday(new Date("2026-05-05T12:00:00Z")), "2026-05-05");
});

test("it holds for the address the issue is open at, and no other", () => {
  showAsIssued({ today: "2024-03-01", time_zone: "UTC", currency: "€" });
  at("/reports", "?open=r1&issue=i1&target=500"); // something chosen on the page
  assert.equal(workspaceToday(), "2024-03-01");
  at("/reports", "?open=r1"); // back to the report itself
  assert.equal(asIssued(), null);
  at("/forecasts", "");
  assert.equal(asIssued(), null);
  assert.notEqual(workspaceToday(), "2024-03-01");
  assert.equal(workspaceCurrency(), "$");
  assert.equal(workspaceTimeZone(), "Asia/Tokyo");
});

test("a live page has none", () => {
  showAsIssued(undefined);
  assert.equal(asIssued(), null);
  assert.equal(workspaceCurrency(), "$");
});
