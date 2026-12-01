import { test } from "node:test";
import assert from "node:assert/strict";
import { isStruck, liveReadings, readingSavedAs, readingStatusText, readingTimeFor, readingWhere } from "./maintenanceReadings.js";

const trail = [
  { id: "a", at: "2026-10-13", value: 3774, status: "replaced", voided_on: "2026-10-13", void_reason: "old reading",
    replaced_by: { id: "b", at: "2026-03-27", value: 3774 } },
  { id: "c", at: "2026-10-01", value: 9000, status: "voided", voided_on: "2026-10-02", void_reason: "fat finger" },
  { id: "b", at: "2026-03-27", value: 3774, status: "correction", reason: "old reading",
    replaces: { id: "a", at: "2026-10-13", value: 3774 } },
  { id: "d", at: "2025-09-08", value: 3000, status: "ok" },
];

test("struck-out readings leave the live list", () => {
  assert.deepEqual(liveReadings(trail).map((r) => r.id), ["b", "d"]);
  assert.deepEqual(liveReadings(undefined), []);
  // A feed's readings carry no status: all of them count.
  assert.equal(liveReadings([{ at: "x", value: 1 }]).length, 1);
  assert.equal(isStruck(trail[0]), true);
  assert.equal(isStruck(trail[2]), false);
});

test("each change says what happened and why", () => {
  assert.equal(readingStatusText(trail[0]), "corrected 2026-10-13 to 3774 on 2026-03-27: old reading");
  assert.equal(readingStatusText(trail[1]), "voided 2026-10-02: fat finger");
  assert.equal(readingStatusText(trail[2], (d) => `<${d}>`), "correction of 3774 on <2026-10-13>: old reading");
  assert.equal(readingStatusText(trail[3]), "");
});

test("a reading's time shows to its precision (#264)", async () => {
  const { readingWhen, readingClock } = await import("./maintenanceReadings.js");
  const fmt = (d) => `[${d}]`;
  assert.equal(readingWhen({ on: "2026-10-19", at: "2026-10-19T00:14:00Z", when: "2026-10-19 10:14", precision: "minute" }, fmt), "2026-10-19 10:14");
  assert.equal(readingWhen({ on: "2026-10-19", at: "2026-10-19", when: "2026-10-19", precision: "day" }, fmt), "[2026-10-19]");
  assert.equal(readingWhen({ on: "2026-10-01", at: "2026-10-01", when: "2026-10", precision: "month" }, fmt), "2026-10");
  assert.equal(readingClock({ when: "2026-10-19 10:14" }), "10:14");
  assert.equal(readingClock({ when: "2026-10-19" }), "");
});

test("a reading's dialog names where its counter is", () => {
  assert.equal(readingWhere({ position: { name: "Rig 2" } }), "on Rig 2");
  assert.equal(readingWhere({ position: null, item: { name: "HP-02" } }), "on item HP-02");
  assert.equal(readingWhere({ location: { name: "Pit 3" } }), "at Pit 3");
  assert.equal(readingWhere({}), "");
});

test("an untouched time follows the day: now today, blank (the day only) on another day; a typed time stays", () => {
  assert.equal(readingTimeFor("2026-09-16", "2026-12-02", "04:50", false, "04:50"), "");
  assert.equal(readingTimeFor("2026-12-02", "2026-12-02", "04:51", false, ""), "04:51");
  assert.equal(readingTimeFor("2026-09-16", "2026-12-02", "04:50", true, "07:00"), "07:00");
});

test("the dialog says what the reading will be stored as", () => {
  assert.equal(readingSavedAs("16 Sep 2026", "", "Australia/Brisbane"), "Saved as 16 Sep 2026 with no time of day.");
  assert.equal(readingSavedAs("1 Dec 2026", "00:00", "Australia/Brisbane"), "Saved as 1 Dec 2026, 00:00 Australia/Brisbane time.");
  assert.equal(readingSavedAs("", "", "UTC"), "");
});
