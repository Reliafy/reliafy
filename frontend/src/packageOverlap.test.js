import { test } from "node:test";
import assert from "node:assert/strict";
import {
  choicesFor, clockHelp, coveredByBody, earlyProblem, foldedSummary, hasSetting, lateNote, lateText, linkWarnings, linkedVisits, othersOnAsset,
  ownListBody, refName, refStatus,
} from "./packageOverlap.js";

const EMPTY = {
  covers: [], joins: [], needs: [], covered_by: [], joined_by: [], needed_by: [],
  early_days: 0, late_days: 14, when_covered: null, clock: "keep",
};
const SERVICE = {
  id: "q", name: "Quarterly service", timing: "fixed", cadence: { unit: "months", text: "every 3 months" },
  tolerance: { amount: 14, unit: "days" }, parent: null, overlap: EMPTY,
};
const STRATEGY = {
  packages: [
    { id: "a", name: "Annual overhaul", status: "active", cadence: { text: "every year" }, overlap: { ...EMPTY, covers: [{ id: "x", name: "X", status: "active" }] } },
    { id: "q", name: "Quarterly service", status: "active", cadence: { text: "every 3 months" }, overlap: EMPTY },
    { id: "m", name: "Monthly inspection", status: "paused", cadence: { text: "every month" }, overlap: EMPTY },
  ],
};

test("hasSetting: any list either way, an early side or a chosen clock", () => {
  assert.equal(hasSetting(null), false);
  assert.equal(hasSetting(EMPTY), false);
  assert.equal(hasSetting({ ...EMPTY, covered_by: [{ id: "a" }] }), true);
  assert.equal(hasSetting({ ...EMPTY, needed_by: [{ id: "a" }] }), true);
  assert.equal(hasSetting({ ...EMPTY, early_days: 30 }), true);
  assert.equal(hasSetting({ ...EMPTY, when_covered: "restart" }), true);
});

test("refName and refStatus: a status in words, never colour alone", () => {
  assert.equal(refName({ id: "z", name: null, status: "missing" }), "Missing package");
  assert.equal(refStatus({ status: "active" }), null);
  assert.deepEqual(refStatus({ status: "paused" }), { word: "paused", tone: "warning" });
  assert.deepEqual(refStatus({ status: "retired" }), { word: "retired", tone: "danger" });
  assert.deepEqual(refStatus({ status: "missing" }), { word: "missing", tone: "danger" });
});

test("foldedSummary: what's set, or the top package for a layer", () => {
  assert.equal(foldedSummary(SERVICE), "");
  const set = { ...SERVICE, overlap: { ...EMPTY, covered_by: [{ id: "a", name: "Annual overhaul" }], early_days: 30, when_covered: "restart" } };
  assert.equal(foldedSummary(set), "Covered by Annual overhaul · 30 days early · counts again");
  assert.equal(foldedSummary({ ...SERVICE, parent: { id: "a", name: "Annual overhaul" }, overlap: null }), "Set on Annual overhaul");
  assert.equal(foldedSummary({ ...SERVICE, overlap: { ...EMPTY, early_days: 1, when_covered: "keep" } }), "1 day early · keeps its own dates");
});

test("lateText and lateNote: the late side is its on-time window", () => {
  assert.equal(lateText(SERVICE), "14 days late");
  assert.equal(lateText({ ...SERVICE, overlap: { ...EMPTY, late_days: 1 } }), "1 day late");
  assert.equal(lateNote(SERVICE), "");
  const hours = { ...SERVICE, tolerance: { amount: 24, unit: "hours" }, overlap: { ...EMPTY, late_days: 0 } };
  assert.equal(lateText(hours), "0 days late");
  assert.match(lateNote(hours), /24 hours/);
});

test("earlyProblem: a whole number of days from 0 to 366", () => {
  for (const ok of ["0", "30", "366", " 7 "]) assert.equal(earlyProblem(ok), null);
  for (const bad of ["", "-1", "367", "2.5", "abc"]) assert.equal(earlyProblem(bad), "Enter a whole number of days from 0 to 366.");
});

test("clockHelp: by its timing says what it gives; a choice says what it's for", () => {
  assert.equal(clockHelp(SERVICE), "By its timing: the plan's dates stay.");
  assert.match(clockHelp({ ...SERVICE, timing: "from_last_visit", overlap: { ...EMPTY, clock: "restart" } }), /counts again/);
  assert.match(clockHelp({ ...SERVICE, cadence: { unit: "hours" }, overlap: { ...EMPTY, clock: "restart" } }), /operating hours/);
  assert.match(clockHelp({ ...SERVICE, overlap: { ...EMPTY, when_covered: "keep" } }), /covered or moved/);
});

test("choicesFor: the asset's other packages not already in the row", () => {
  assert.deepEqual(choicesFor(STRATEGY, SERVICE, "joins").map((o) => o.value), ["a", "m"]);
  const linked = { ...SERVICE, overlap: { ...EMPTY, covered_by: [{ id: "a", name: "Annual overhaul" }] } };
  assert.deepEqual(choicesFor(STRATEGY, linked, "covered_by").map((o) => o.value), ["m"]);
  assert.equal(choicesFor(STRATEGY, SERVICE, "joins")[1].hint, "every month · paused");
  assert.deepEqual(choicesFor(null, SERVICE, "joins"), []);
  const covering = { ...SERVICE, overlap: { ...EMPTY, covers: [{ id: "m" }] } };
  assert.deepEqual(choicesFor(STRATEGY, covering, "needs").map((o) => o.value), ["a"]);
  assert.deepEqual(choicesFor(STRATEGY, covering, "covered_by").map((o) => o.value), ["a", "m"]);
  assert.deepEqual(othersOnAsset(STRATEGY, SERVICE).map((p) => p.id), ["a", "m"]);
});

test("ownListBody: the whole list, with one added or taken off", () => {
  const pkg = { ...SERVICE, overlap: { ...EMPTY, joins: [{ id: "m" }] } };
  assert.deepEqual(ownListBody(pkg, "joins", "a", true), { joins: ["m", "a"] });
  assert.deepEqual(ownListBody(pkg, "joins", "m", true), { joins: ["m"] });
  assert.deepEqual(ownListBody(pkg, "joins", "m", false), { joins: [] });
  assert.deepEqual(ownListBody(SERVICE, "needs", "a", true), { needs: ["a"] });
});

test("coveredByBody: written on the other package, its covers kept", () => {
  const overhaul = STRATEGY.packages[0];
  assert.deepEqual(coveredByBody(overhaul, "q", true), { covers: ["x", "q"] });
  assert.deepEqual(coveredByBody({ overlap: { ...EMPTY, covers: [{ id: "x" }, { id: "q" }] } }, "q", false), { covers: ["x"] });
  assert.deepEqual(coveredByBody({ overlap: null }, "q", true), { covers: ["q"] });
});

test("its next visits under the links: only once a link covers or moves them", () => {
  const visits = [{ due: "2027-08-15", on: "2027-08-15", how: "held", number: 3, with: null, none_in_time: [], kept_for: null },
    { due: "2027-11-15", on: "2027-11-02", how: "covered", number: 4, with: { id: "a", name: "Annual overhaul" }, none_in_time: [], kept_for: null }];
  const read = (overlap) => ({ packages: [{ ...STRATEGY.packages[1], overlap, visits }] });
  assert.deepEqual(linkedVisits(read(EMPTY), SERVICE), []);
  assert.deepEqual(linkedVisits(read({ ...EMPTY, covers: [{ id: "m" }] }), SERVICE), []); // its own dates don't move
  assert.deepEqual(linkedVisits(read({ ...EMPTY, covered_by: [{ id: "a" }] }), SERVICE).map((r) => [r.due, r.text]),
    [["2027-08-15", ""], ["2027-11-15", "covered by Annual overhaul on 2 Nov 2027"]]);
  assert.deepEqual(linkedVisits(null, SERVICE), []);
});

test("a visit held all the same is said on its own page, and on that of the package that covers it", () => {
  const read = { ...STRATEGY, flags: [{ kind: "limit_no_room", package: "q", covers: "a", due: "2027-11-15", text: "Held, though Annual overhaul covers it: Check the guard would go past its own limit on 1 Dec 2027" },
    { kind: "same_day_only", package: "a", covers: "q" }] };
  assert.deepEqual(linkWarnings(read, SERVICE),
    ["15 Nov 2027: held, though Annual overhaul covers it: Check the guard would go past its own limit on 1 Dec 2027."]);
  assert.deepEqual(linkWarnings(read, { id: "a" }),
    ["Quarterly service, 15 Nov 2027: held, though Annual overhaul covers it: Check the guard would go past its own limit on 1 Dec 2027."]);
  assert.deepEqual(linkWarnings(read, { id: "m" }), []);
  assert.deepEqual(linkWarnings(null, SERVICE), []);
});
