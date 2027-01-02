import test from "node:test";
import assert from "node:assert/strict";
import {
  flagNotes, meetLines, strategyHeading, strategyRows, strategyScope, strategySubtitle, windowText,
} from "./explorerStrategy.js";

// A strategy read as the server gives it (GET /api/maintenance/packages/strategy): longest first.
const ref = (id, name, status = "active") => ({ id, name, status });
const ov = (over = {}) => ({
  covers: [], joins: [], needs: [], covered_by: [], joined_by: [], needed_by: [],
  early_days: 0, late_days: 0, when_covered: null, clock: "keep", text: "", ...over,
});
const read = {
  asset: { kind: "position", id: "drive", name: "Conveyor drive" },
  packages: [
    { id: "ann", name: "Annual overhaul", status: "active", timing: "rule", cadence: { every: 1, unit: "years", text: "first Tuesday of November" },
      trade: "", shutdown: true, overlap: ov({ covers: [ref("qtr", "Quarterly service"), ref("mon", "Monthly inspection")] }) },
    { id: "qtr", name: "Quarterly service", status: "active", timing: "last", cadence: { every: 3, unit: "months", text: "every 3 months, counted from the day it was done" },
      trade: "", shutdown: false, overlap: ov({ early_days: 30, late_days: 14, clock: "restart", covered_by: [ref("ann", "Annual overhaul")] }) },
    { id: "mon", name: "Monthly inspection", status: "paused", timing: "rule", cadence: { every: 1, unit: "months", text: "first Monday of every month" },
      trade: "", shutdown: false, overlap: ov({ clock: "keep", covered_by: [ref("ann", "Annual overhaul")], needs: [ref("gone", null, "missing")] }) },
  ],
  flags: [
    { kind: "same_day_only", package: "ann", covers: "mon" },
    { kind: "linked_package_paused", package: "ann", covers: "mon" },
    { kind: "linked_package_missing", package: "mon", needs: "gone" },
  ],
};

test("the window: on the day with none either side, else days early and late", () => {
  assert.equal(windowText(ov()), "on the day");
  assert.equal(windowText(ov({ early_days: 30, late_days: 14 })), "30 d early, 14 d late");
  assert.equal(windowText(ov({ early_days: 0, late_days: 3 })), "0 d early, 3 d late");
  assert.equal(windowText(null), "—");
});

test("how visits meet: one line per kind of link, the clock on the covered-by line, names linked only when they're this asset's", () => {
  const ids = new Set(["ann", "qtr", "mon"]);
  assert.deepEqual(meetLines(read.packages[0], ids).map((l) => [l.words, l.packages.map((p) => p.name), l.clock]),
    [["covers", ["Quarterly service", "Monthly inspection"], null]]);
  assert.deepEqual(meetLines(read.packages[1], ids).map((l) => [l.words, l.clock]), [["covered by", "counts again from it"]]);
  const mon = meetLines(read.packages[2], ids);
  assert.deepEqual(mon.map((l) => [l.words, l.clock]), [["covered by", "keeps its dates"], ["needs", "keeps its dates"]]);
  // The clock is this package's own: it goes with what it joins or needs, never with those that join it.
  assert.deepEqual(meetLines({ overlap: ov({ clock: "restart", joins: [ref("ann", "Annual overhaul")], joined_by: [ref("mon", "Monthly inspection")] }) }, ids)
    .map((l) => [l.words, l.clock]), [["joins", "counts again from it"], ["joined by", null]]);
  // A package that's gone: no name and no link.
  assert.deepEqual(mon[1].packages[0], { id: "gone", name: null, status: "missing", here: false });
  // One not on this asset: named, not linked.
  assert.equal(meetLines({ overlap: ov({ joins: [ref("far", "Far package")] }) }, ids)[0].packages[0].here, false);
  assert.deepEqual(meetLines({ overlap: null }), []);
});

test("the flags as notes on their rows: facts, with what to do", () => {
  const notes = flagNotes(read);
  assert.deepEqual(notes.ann, [
    "Covers Monthly inspection only when they fall on the same day: Monthly inspection has no window. Set one on Monthly inspection.",
    "Monthly inspection is paused.",
  ]);
  assert.deepEqual(notes.mon, ["A package it needs no longer exists."]);
  assert.deepEqual(flagNotes({ packages: read.packages, flags: [{ kind: "limit_no_room", package: "qtr", covers: "ann", due: "2027-11-15",
    text: "Held, though Annual overhaul covers it: Check the guard would go past its own limit on 1 Dec 2027" }] }).qtr,
  ["Held, though Annual overhaul covers it: Check the guard would go past its own limit on 1 Dec 2027."]);
  const more = flagNotes({
    packages: [{ id: "a", name: "A", overlap: ov({ needs: [ref("b", "Shutdown B")], joins: [ref("c", "Other C")] }) },
      { id: "b", name: "Shutdown B", overlap: ov() }],
    flags: [{ kind: "needs_not_a_shutdown", package: "a", needs: "b" }, { kind: "linked_package_other_asset", package: "a", joins: "c" },
      { kind: "linked_package_retired", package: "a", needs: "b" }, { kind: "something_new", package: "a", needs: "b" }],
  });
  assert.deepEqual(more.a, ["Shutdown B isn't set as a shutdown.", "Other C is on another asset.", "Shutdown B is retired."]);
});

test("the rows keep the read's order (longest first) with their status, shutdown, cadence and notes", () => {
  const rows = strategyRows(read);
  assert.deepEqual(rows.map((r) => [r.name, r.every, r.window, r.status, r.shutdown, r.notes.length]), [
    ["Annual overhaul", "first Tuesday of November", "on the day", "active", true, 2],
    ["Quarterly service", "every 3 months, counted from the day it was done", "30 d early, 14 d late", "active", false, 0],
    ["Monthly inspection", "first Monday of every month", "on the day", "paused", false, 1],
  ]);
  const visits = [2, 3, 4, 5, 6].map((n) => ({ due: `2027-0${n}-15`, on: `2027-0${n}-15`, how: "held", number: n, with: null, none_in_time: [], kept_for: null }));
  visits[1] = { ...visits[1], on: "2027-03-02", how: "covered", with: { id: "ann", name: "Annual overhaul" } };
  assert.deepEqual(strategyRows({ ...read, packages: [{ ...read.packages[1], visits }] })[0].visits.map((v) => [v.due, v.text]),
    [["2027-02-15", ""], ["2027-03-15", "covered by Annual overhaul on 2 Mar 2027"], ["2027-04-15", ""], ["2027-05-15", ""]]);
  assert.deepEqual(strategyRows({ packages: [], flags: [] }), []);
  assert.deepEqual(strategyRows(null), []);
});

test("whose packages: the asset's name over the table, and a line when the row is inside it", () => {
  assert.equal(strategyHeading(read), "Packages on Conveyor drive");
  assert.equal(strategyHeading(null), "Packages on this asset");
  assert.equal(strategySubtitle(read, { key: "drive", ref: { name: "Conveyor drive" } }), null);
  assert.equal(strategySubtitle(read, { key: "gearbox", ref: { name: "Gearbox" } }),
    "Gearbox is part of Conveyor drive: packages are set for the whole asset.");
  // A position reads the strategy; a place says why it has none; anything else has nothing.
  assert.equal(strategyScope({ type: "pos" }), "position");
  assert.equal(strategyScope({ type: "loc" }), "place");
  assert.equal(strategyScope({ type: "item" }), "none");
});
