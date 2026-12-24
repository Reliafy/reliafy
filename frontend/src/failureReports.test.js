import test from "node:test";
import assert from "node:assert/strict";
import {
  CONSEQUENCES, DEFAULT_FILTERS, DESIGN_FILTERS, OPEN_STATUSES, STATUSES, STATUS_CHIPS, canMoveTo, closeBlock, consequenceLabel,
  consequenceShort, countsSentence, defaultFoundBy, filtering, filtersOn, fmtWhen, historyRows, isOpen, itemOn, itemText, levelText, nextStatus,
  builtItemChoices, builtItemPlace, reportsCsv, lifeDataText, positionsInScope, positionsWithin, ALL_STATUSES, queryParams, repeatSentence, reportLink, scopeOf, signOffText, statusLabel, actionWhoText, openFor, unreportedText,
} from "./failureReports.js";
import { buildDisplay } from "./assetTree.js";

test("the item a failure was on is the one there that day, not the one fitted since", () => {
  const fits = [
    { from: "2027-01-14", to: null, item: { serial: "C" } },
    { from: "2026-06-16", to: "2027-01-14", end_reason: "failure", item: { serial: "B" } },
    { from: "2025-05-29", to: "2026-06-16", end_reason: "failure", item: { serial: "A" } },
  ];
  assert.equal(itemOn(fits, "2026-01-01").serial, "A");
  assert.equal(itemOn(fits, "2026-06-16").serial, "A"); // swapped that day for the failure: the one that came out
  assert.equal(itemOn(fits, "2027-01-14").serial, "B");
  assert.equal(itemOn(fits, "2027-01-15").serial, "C");
  assert.equal(itemOn(fits, "2024-01-01"), null);
  assert.equal(itemOn(fits, "").serial, "C"); // no day given: what's there now
  // Swapped on a planned visit that day: the new one is what's there when something fails.
  assert.equal(itemOn([{ ...fits[0] }, { ...fits[1], end_reason: "planned" }], "2027-01-14").serial, "C");
  assert.equal(itemOn(undefined, "2027-01-14"), null);
});

test("the loop in order, Rejected outside it", () => {
  assert.deepEqual(STATUSES, ["reported", "investigating", "corrective_action", "verifying", "closed"]);
  assert.deepEqual(OPEN_STATUSES, ["reported", "investigating", "corrective_action", "verifying"]);
  assert.equal(nextStatus("reported"), "investigating");
  assert.equal(nextStatus("verifying"), "closed");
  assert.equal(nextStatus("closed"), null);
  assert.equal(nextStatus("rejected"), null);
  assert.ok(isOpen("corrective_action"));
  assert.ok(!isOpen("closed") && !isOpen("rejected"));
  assert.equal(statusLabel("corrective_action"), "Corrective action");
  assert.deepEqual(STATUS_CHIPS.map((c) => c.id), ["open", ...STATUSES, "no_fault_found", "rejected", "all"]);
  assert.equal(statusLabel("no_fault_found"), "No fault found");
  assert.ok(!isOpen("no_fault_found"));
  assert.deepEqual(ALL_STATUSES, [...STATUSES, "rejected", "no_fault_found"]);
  assert.equal(STATUS_CHIPS[0].label, "Open");
});

test("what a status may move to: open any way, close only verified, reopen from the end", () => {
  assert.ok(canMoveTo("reported", "verifying"));
  assert.ok(canMoveTo("verifying", "reported"));
  assert.ok(canMoveTo("investigating", "rejected"));
  assert.ok(!canMoveTo("verifying", "closed"));
  assert.ok(canMoveTo("verifying", "closed", { verified: true }));
  assert.ok(!canMoveTo("closed", "rejected"));
  assert.ok(canMoveTo("closed", "investigating"));
  assert.ok(canMoveTo("rejected", "reported"));
  assert.ok(canMoveTo("investigating", "no_fault_found"));
  assert.ok(!canMoveTo("no_fault_found", "rejected") && !canMoveTo("closed", "no_fault_found"));
  assert.ok(canMoveTo("no_fault_found", "investigating"));
  assert.ok(!canMoveTo("reported", "reported"));
  assert.ok(!canMoveTo("reported", "nope"));
});

test("the words: consequence, item line, repeat check, sign-off", () => {
  assert.equal(consequenceLabel("operational"), "Operational (output or quality)");
  assert.equal(consequenceShort("operational"), "Operational");
  assert.equal(consequenceLabel(null), "Not sure");
  assert.equal(CONSEQUENCES.at(-1).id, "");
  assert.equal(itemText(null), "");
  assert.equal(itemText({ name: "Pump unit 7", serial: "MU-7", part: { part_number: "P-1234", name: "KSB Etanorm" }, exists: true }),
    "Pump unit 7 · serial MU-7 · part P-1234 KSB Etanorm");
  assert.equal(itemText({ name: "Pump unit 7", serial: "", part: null, item_class: { name: "Centrifugal pump" }, exists: false }),
    "Pump unit 7 · Centrifugal pump (no longer in the register)");
  assert.equal(repeatSentence(null), "");
  assert.equal(repeatSentence({ since: "2026-10-12", repeats: 0, same_mode_repeats: 0, latest: null }, (d) => d),
    "No repeat failure at this position since 2026-10-12.");
  assert.equal(repeatSentence({ since: "2026-10-12", repeats: 2, same_mode_repeats: 1, latest: "2026-10-30" }, (d) => `[${d}]`),
    "2 repeat failures at this position since [2026-10-12], 1 of the same failure mode.");
  assert.equal(repeatSentence({ since: "2026-10-12", set: true, repeats: 0, same_mode_repeats: 0 }),
    "No repeat failure at this position since 2026-10-12 (the day set for the check).");
  // Counted from a day still to come: no clean record to report yet.
  const later = { since: "2027-02-12", repeats: 0, same_mode_repeats: 0 };
  assert.equal(repeatSentence(later, (d) => d, "2027-01-20"), "Repeat failures are counted from 2027-02-12.");
  assert.equal(repeatSentence(later, (d) => d, "2027-02-13"), "No repeat failure at this position since 2027-02-12.");
  assert.equal(repeatSentence({ since: null, repeats: 1, same_mode_repeats: 0 }), "1 repeat failure at this position, none of the same failure mode.");
  assert.equal(signOffText("Closed", { on: "2026-10-12", by: "Sam", note: "Seal replaced" }, (d) => d), "Closed on 2026-10-12 by Sam: Seal replaced");
  assert.equal(signOffText("Rejected", { on: "2026-10-12", by: "", note: "" }), "Rejected on 2026-10-12");
  assert.equal(signOffText("Closed", null), "");
  assert.deepEqual([openFor("2027-01-18", "2027-08-09"), openFor("2027-01-18", "2027-01-19"), openFor("2027-01-18", "2027-01-18"), openFor(null, "2027-01-18")],
    ["open 203 days", "open 1 day", "", ""]);
  assert.deepEqual([unreportedText(2), unreportedText(1), unreportedText(0), unreportedText(undefined)],
    ["2 more failures with no report", "1 more failure with no report", "", ""]);
  // An action recorded months after it was done says both days.
  const late = historyRows([{ at: "2027-08-09T15:00:00Z", change: "Action done: Rewrite CP-14 (Read to nights)" }], (d) => `day ${d}`,
    [{ what: "Rewrite CP-14", status: "done", done_on: "2027-02-10", ended: { on: "2027-08-09" } }]);
  assert.equal(late[0].change, "Action done: Rewrite CP-14 (Read to nights) · done on day 2027-02-10");
  assert.deepEqual(historyRows([{ change: "a" }, { change: "b" }]).map((h) => h.change), ["b", "a"]);
  const given = [{ change: "Given to Robin Vale, by 2027-01-22: Look by 2027-01-20?" }, { change: "Given to Lee: By 2027-01-22" }];
  assert.deepEqual(historyRows(given, (d) => `day ${d}`).map((h) => h.change), ["Given to Lee: By 2027-01-22", "Given to Robin Vale, by day 2027-01-22: Look by 2027-01-20?"]);
  assert.equal(historyRows([{ change: "What will show it worked, counted from 2027-02-12, to look at on 2027-08-06: Dry from 2027-02-12" }], (d) => `day ${d}`)[0].change,
    "What will show it worked, counted from day 2027-02-12, to look at on day 2027-08-06: Dry from 2027-02-12");
  assert.equal(defaultFoundBy({ displayName: "Dev User", email: "dev@local" }), "Dev User");
  assert.equal(defaultFoundBy({ email: "dev@local" }), "dev@local");
  assert.equal(defaultFoundBy(null), "");
});

test("the counts sentence names the scope", () => {
  const counts = { reported: 2, investigating: 1, corrective_action: 0, verifying: 0, closed: 3, rejected: 1, open: 3 };
  assert.equal(countsSentence(counts, { kind: "position", positions: 13 }), "3 open · 7 in all, at this position and the 12 positions inside it");
  assert.equal(countsSentence(counts, { kind: "position", positions: 1 }), "3 open · 7 in all, at this position");
  assert.equal(countsSentence(counts, { kind: "location", positions: 4 }, { kind: "loc" }), "3 open · 7 in all, at this location (4 positions)");
  assert.equal(countsSentence({ open: 1, reported: 1 }, { kind: "item" }, { kind: "item" }), "1 open · 1 in all, on this item");
  assert.equal(countsSentence(null, null), "0 open · 0 in all, at this position");
  // A product's design position: the reports on the items built from it.
  assert.equal(countsSentence(counts, { kind: "design", positions: 9, items: 3 }), "3 open · 7 in all, on the 3 items built from this product");
  assert.equal(countsSentence({ open: 1, reported: 1 }, { kind: "design", items: 1 }), "1 open · 1 in all, on the 1 item built from this product");
  assert.equal(countsSentence({}, { kind: "design", items: 0 }), "0 open · 0 in all, no items built from this product yet");
});

test("the level under the row picked, and the scope of a row", () => {
  assert.equal(levelText(["Circulation", "Pump"]), "Circulation › Pump");
  assert.equal(levelText([]), "");
  assert.equal(levelText(null), "");
  assert.deepEqual(scopeOf({ type: "pos", key: "p1" }), { position_id: "p1" });
  assert.deepEqual(scopeOf({ type: "loc", key: "l1" }), { location_id: "l1" });
  assert.deepEqual(scopeOf({ type: "item", key: "i1" }), { item_id: "i1" });
  assert.equal(scopeOf({ type: "group", key: "G:x" }), null);
  assert.equal(scopeOf(null), null);
});

test("the filters as the server's query", () => {
  assert.deepEqual(queryParams(DEFAULT_FILTERS, { position_id: "p1" }), { position_id: "p1", below: 1, status: "open", limit: 50 });
  assert.deepEqual(queryParams({ status: "all", sort: "status", q: "  seal " }, { location_id: "l1" }, { limit: 20, offset: 40 }),
    { location_id: "l1", sort: "status", q: "seal", limit: 20, offset: 40 });
  assert.deepEqual(queryParams({ status: "closed", consequence: "safety", failure_mode_id: "m1", since: "2026-01-01", until: "2026-02-01" }, { item_id: "i1" }),
    { item_id: "i1", status: "closed", consequence: "safety", failure_mode_id: "m1", since: "2026-01-01", until: "2026-02-01", limit: 50 });
  assert.deepEqual(queryParams(null, { position_id: "p1", below: false }), { position_id: "p1", below: 0, status: "open", limit: 50 });
  assert.ok(!filtering(DEFAULT_FILTERS));
  assert.ok(filtering({ status: "all" }));
  assert.ok(filtering({ q: "x" }));
  assert.ok(!filtering({ q: "  " }));
  // A design's list: every report, open ones first (the loop's order), and that isn't narrowing it.
  assert.deepEqual(queryParams(DESIGN_FILTERS, { position_id: "d1" }), { position_id: "d1", below: 1, sort: "status", limit: 50 });
  assert.ok(!filtering(DESIGN_FILTERS, DESIGN_FILTERS));
  assert.ok(filtering({ ...DESIGN_FILTERS, status: "open" }, DESIGN_FILTERS));
  assert.ok(filtering({ ...DESIGN_FILTERS, consequence: "safety" }, DESIGN_FILTERS));
});

test("the built items a report can be filed on from a design, by serial", () => {
  const items = [
    { serial: "0010", position: { id: "p10", name: "Motor 1" } },
    { serial: "0009", position: { id: "p9", name: "Motor 1" } },
    { serial: "0008", position: { id: "p8", name: "Motor 1", retired: true } },
    { serial: "", position: { id: "px", name: "Motor 1" } },
    { serial: "0007" },
  ];
  const got = builtItemChoices(items);
  assert.deepEqual(got.map((c) => c.id), ["px", "p9", "p10"]);
  assert.deepEqual(got[1], { id: "p9", name: "Motor 1", serial: "0009", label: "Serial 0009" });
  assert.equal(got[0].label, "(no serial)");
  assert.deepEqual(builtItemChoices(null), []);
  assert.equal(builtItemPlace(got[1]), "Motor 1 on serial 0009");
  assert.equal(builtItemPlace(got[0]), "Motor 1 on an item with no serial");
  assert.equal(builtItemPlace({ id: "t", name: "Pump skid · 0007", serial: "0007" }), "Pump skid · 0007");
  assert.equal(builtItemPlace(null), "");
});

test("why a report can't be closed, in words", () => {
  assert.equal(closeBlock({ status: "verifying", verification: { result: "worked" }, can: { close: true } }), null);
  assert.equal(closeBlock({ status: "verifying", verification: null, can: { close: false } }),
    "Record a verification first: did the corrective action work?");
  assert.match(closeBlock({ status: "verifying", verification: { result: "not_worked" }, can: { close: false } }), /didn't work/);
  assert.equal(closeBlock({ status: "closed", verification: { result: "worked" }, can: { close: false } }), "Reopen the report first.");
  assert.equal(closeBlock({ status: "verifying", can: { close: false, reasons: ["The server's words."] } }), "The server's words.");
  assert.equal(closeBlock({ status: "verifying", can: { close: false, reasons: "One reason." } }), "One reason.");
  assert.equal(closeBlock(null), null);
});

test("the positions a report can be filed at from a row", () => {
  const DATA = {
    positions: [
      { id: "pool", name: "Swimming pool", parent_id: null, location_id: "site" },
      { id: "circ", name: "Circulation", parent_id: "pool" },
      { id: "pump", name: "Filter pump", parent_id: "circ", item: { id: "u1", name: "Pump unit" } },
      { id: "shedpos", name: "Shed heater", parent_id: null, location_id: "shed" },
    ],
    locations: [{ id: "site", name: "Site", parent_id: null }, { id: "shed", name: "Pump shed", parent_id: "site" }],
    spares: [], unhomed: [],
  };
  const d = buildDisplay(DATA, "positions");
  assert.deepEqual(positionsInScope(d, d.rows.get("pool")).map((p) => `${"-".repeat(p.depth)}${p.id}`), ["pool", "-circ", "--pump"]);
  assert.deepEqual(positionsInScope(d, d.rows.get("pump")).map((p) => p.id), ["pump"]);
  const l = buildDisplay(DATA, "locations");
  const atSite = positionsInScope(l, l.rows.get("site")).map((p) => p.id);
  assert.ok(atSite.includes("pool") && atSite.includes("shedpos"));
  // An item fitted to a position: that position.
  const u1 = { key: "u1", type: "item", ref: { id: "u1", name: "Pump unit", fitted_to: { id: "pump", name: "Filter pump" } }, kids: [], parent: null };
  assert.deepEqual(positionsInScope(d, u1).map((p) => p.id), ["pump"]);
  assert.deepEqual(positionsInScope(null, null), []);
});

test("a history line's time reads day first on a 24-hour clock", () => {
  // No zone on the timestamp: it's shown as written, so the same on any machine.
  assert.equal(fmtWhen("2026-11-01T14:05:00"), "1 Nov 2026, 14:05");
  assert.equal(fmtWhen("2026-11-01T08:04:00"), "1 Nov 2026, 08:04");
  assert.equal(fmtWhen(""), "");
  assert.equal(fmtWhen("some time ago"), "some time ago");
});

test("a report says what it does to the life data, and opens from a work order", () => {
  assert.equal(lifeDataText({ counts: true, on: "2026-11-09", item: { name: "Diaphragm", serial: "D2" }, replaced: false }),
    "In the life data: Diaphragm (D2) counts as failed on 2026-11-09. If it's replaced later for this failure, that ends the same life: not a second failure.");
  assert.match(lifeDataText({ counts: true, on: "2026-11-09", item: null, replaced: true }), /^In the life data: The item counts as failed on 2026-11-09\. Its replacement ends the same life/);
  // The age it failed at was in no part of the app the report could be read from.
  assert.match(lifeDataText({ counts: true, on: "2026-12-13", item: { name: "Pump" }, life: { x: 846, from: "2024-08-19" } }),
    /counts as failed on 2026-12-13, after 846 days \(2\.3 years\) fitted here\. If/);
  assert.equal(lifeDataText({ counts: false, why: "rejected: not counted as a failure" }), "Not in the life data: rejected: not counted as a failure.");
  assert.equal(lifeDataText(null), "");
  assert.equal(reportLink({ id: "r1", position_id: "p1" }), "/asset-register/explorer?arrange=positions&tab=reports&sel=p1&report=r1");
});

test("where on a built item a report can go: its top, then every position inside it, with the way down", () => {
  const rows = [
    { id: "top", name: "Skid · 0001", parent_id: "site" },
    { id: "ps2", name: "Pump set 2", parent_id: "top" },
    { id: "ps1", name: "Pump set 1", parent_id: "top" },
    { id: "c1", name: "Flexible coupling", parent_id: "ps1" },
    { id: "other", name: "Elsewhere", parent_id: "site" },
  ];
  assert.deepEqual(positionsWithin(rows, "top"), [
    { id: "top", name: "Skid · 0001", path: [] },
    { id: "ps1", name: "Pump set 1", path: [] },
    { id: "c1", name: "Flexible coupling", path: ["Pump set 1"] },
    { id: "ps2", name: "Pump set 2", path: [] },
  ]);
  assert.deepEqual(positionsWithin(rows, "nope"), []);
  assert.deepEqual(positionsWithin(null, "top"), []);
});

test("a report with no item, and a no fault found, say why they aren't in the life data", () => {
  assert.equal(lifeDataText({ counts: false, no_item: true, why: "nothing was fitted at this position that day" }),
    "Not in the life data: nothing was fitted at this position that day.");
  assert.match(lifeDataText({ counts: false, removal: true, why: "no fault found: kept as a removal, not counted as a failure" }),
    /^Not in the life data: no fault found/);
});

test("saving an investigation sends only what changed, with what was read", async () => {
  const { investigationBody } = await import("./failureReports.js");
  const inv = { notes: "Winding burnt", root_cause_category: "design", root_cause: "", whys: ["No grease"] };
  // Nothing changed: nothing to put over anyone's words.
  assert.deepEqual(investigationBody(inv, { notes: " Winding burnt ", category: "design", rootCause: "", whys: ["No grease", ""] }), { base: {} });
  // One field changed: that field, and what it was.
  assert.deepEqual(investigationBody(inv, { notes: "Winding burnt", category: "design", rootCause: "Undersized", whys: ["No grease"] }),
    { root_cause: "Undersized", base: { root_cause: "" } });
  // A category cleared goes as "" (null would keep the old one); the first save has an empty base.
  assert.deepEqual(investigationBody(inv, { notes: "Winding burnt", category: "", rootCause: "", whys: ["No grease"] }),
    { root_cause_category: "", base: { root_cause_category: "design" } });
  assert.deepEqual(investigationBody(null, { notes: "Dry", category: "", rootCause: "", whys: ["", "Why"] }),
    { notes: "Dry", whys: ["Why"], base: { notes: "", whys: [] } });
});

test("who added an action and who finished it", () => {
  const added = { on: "2026-12-01", by: "Ana" };
  assert.equal(actionWhoText({ status: "open", added, ended: null }), "added by Ana");
  assert.equal(actionWhoText({ status: "done", done_on: "2026-12-12", added, ended: { on: "2026-12-13", by: "Ben", status: "done" } }),
    "added by Ana · done by Ben, 2026-12-12, recorded 2026-12-13");
  assert.equal(actionWhoText({ status: "done", done_on: "2026-12-12", added, ended: { on: "2026-12-12", by: "Ben", status: "done" } }),
    "added by Ana · done by Ben, 2026-12-12");
  assert.equal(actionWhoText({ status: "dropped", added, ended: { on: "2026-12-13", by: "Cy", status: "dropped" } }, (d) => `[${d}]`),
    "added by Ana · dropped by Cy, [2026-12-13]");
  // From before anyone was recorded: what's known.
  assert.equal(actionWhoText({ status: "done", done_on: "2026-12-12", added: { by: "" } }), "done, 2026-12-12");
  assert.equal(actionWhoText({ status: "open" }), "");
  assert.equal(actionWhoText(null), "");
});

test("the list's count says how many aren't failures", () => {
  const counts = { open: 2, investigating: 2, closed: 3 };
  assert.equal(countsSentence(counts, { positions: 1 }, { notFailures: 1 }), "2 open · 5 in all (1 not a failure), at this position");
  assert.equal(countsSentence(counts, { positions: 1 }, { notFailures: 2 }), "2 open · 5 in all (2 not failures), at this position");
  // Something to look at hasn't been decided yet: it isn't called "not a failure" until it has.
  assert.equal(countsSentence({ open: 1, reported: 1 }, { positions: 1 }, { notFailures: 1, undecided: 1 }), "1 open · 1 in all (1 to look at), at this position");
  assert.equal(countsSentence(counts, { positions: 1 }, { notFailures: 3, undecided: 1 }), "2 open · 5 in all (1 to look at, 2 not failures), at this position");
});

test("how many of the list's controls are in force, for the button they fold behind", () => {
  assert.equal(filtersOn(DEFAULT_FILTERS), 0);
  assert.equal(filtersOn({ ...DEFAULT_FILTERS, status: "all" }), 0); // the chips show it
  assert.equal(filtersOn({ ...DEFAULT_FILTERS, since: "2026-01-01", sort: "oldest" }, " seal "), 3);
  assert.equal(filtersOn(DESIGN_FILTERS, "", DESIGN_FILTERS), 0);
});

test("the list as a sheet: how long each took, and the failures nobody reported under it", () => {
  const base = { title: "Seal leaking", level: ["Line 2", "P-302"], position: { name: "P-302" }, item: { name: "Seal", serial: "S-1" }, occurred_on: "2026-01-02",
    filed_on: "2026-01-03", failure: true, failure_mode: null, consequence: null, with: null, open_actions: 0 };
  const [head, closed, open, look, none] = reportsCsv([
    { ...base, label: "FR-1", status: "closed", closed_on: "2026-01-13" }, { ...base, label: "FR-2", status: "investigating", with: { name: "Alex Reid" }, open_actions: 2 },
    { ...base, label: "FR-3", status: "closed", closed_on: "2026-01-03", failure: false, to_look_at: true, with: { name: "Robin Vale" } }],
  [{ position: { name: "P-304", path: [{ name: "Line 2" }] }, on: "2026-03-01", item: "Seal", serial: "S-9", failure_mode: "Leaks", how: "removed for a failure" }], "2026-02-02");
  const of = (row) => Object.fromEntries(head.map((h, i) => [h, row[i]]));
  assert.equal(of(closed)["Days from report to sign-off"], 10);
  assert.equal(of(closed)["Days open so far"], "");
  assert.deepEqual([of(open)["Days open so far"], of(open).With, of(open)["Open actions"], of(open).Position], [30, "Alex Reid", 2, "Line 2 › P-302"]);
  assert.equal(of(look)["Counts as a failure"], "No");
  assert.equal(of(look).With, ""); // closed: with nobody now
  assert.deepEqual([of(none).Report, of(none).Position, of(none).Serial, of(none).Happened, of(none)["Counts as a failure"], of(none)["What happened"]],
    ["No report", "Line 2 › P-304", "S-9", "2026-03-01", "Yes", "Removed for a failure"]);
  assert.ok([closed, open, look, none].every((r) => r.length === head.length));
});
