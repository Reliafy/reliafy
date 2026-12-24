import test from "node:test";
import assert from "node:assert/strict";
import {
  ASSET_COLUMNS, PERSON_COLUMNS, UP_COLUMNS, amountColumns, amountText, answerText, asked, bare, firstDay, hasPeople, listCount, listScope, listTitle, money, moneySaid, monthChart, partRows, placeOptions, query,
  rowText, shortMonth, tiles, unnamedRepairs, upText, withList, withPeriod, withPlace,
} from "./maintenancePerformance.js";

const Q = (s) => new URLSearchParams(s);
const TODAY = "2026-12-24";
const months = (n) => Array.from({ length: n }, (_, i) => {
  const at = 2026 * 12 + 12 - n + i;
  const m = (at % 12) + 1;
  return { key: `${Math.floor(at / 12)}-${String(m).padStart(2, "0")}`, label: `${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][m - 1]} ${Math.floor(at / 12)}` };
});

const visits = {
  key: "visits", title: "Done on time", answer: "3 of 6 visits on time: 50%.", of: 6, value: 3, share: 0.5, count: 8,
  parts: [["on_time", "On time", 3], ["late", "Late", 1], ["deferred", "Deferred past its original window", 2], ["skipped", "Skipped", 0],
    ["waiting", "Still inside its window", 2], ["unjudged", "Couldn't be judged", 0]].map(([key, label, value]) => ({ key, label, value })),
  months: { "2026-11": { on_time: 1, late: 1, deferred: 2 }, "2026-12": { on_time: 2, waiting: 2 } },
};
const cost = {
  key: "cost", title: "Cost", answer: "602 on 2 work orders: …", total: 602.5, count: 2,
  parts: [{ key: "labour", label: "Labour", value: 320 }, { key: "parts", label: "Parts", value: 70.5 }, { key: "other", label: "Other", value: 212 }],
  months: { "2026-12": { labour: 320, parts: 70.5, other: 212 } },
};

test("the usual period is the last 12 months, each from the first of a month", () => {
  assert.equal(firstDay(TODAY, 1), "2026-12-01");
  assert.equal(firstDay(TODAY, 3), "2026-10-01");
  assert.equal(firstDay(TODAY, 12), "2026-01-01");
  assert.equal(firstDay("2026-02-10", 3), "2025-12-01");
  assert.deepEqual(query(asked(Q(""), TODAY)), { start: "2026-01-01", end: TODAY });
  assert.equal(asked(Q("period=99"), TODAY).period, "12");
});

test("the address keeps the period, the place and the list, and opens on them", () => {
  const q = withList(withPlace(withPeriod(Q(""), "3"), { kind: "position", id: "p1" }), "visits", { part: "late", month: "2026-11" });
  const a = asked(q, TODAY);
  assert.deepEqual(query(a), { start: "2026-10-01", end: TODAY, position_id: "p1" });
  assert.deepEqual(a.list, { figure: "visits", part: "late", month: "2026-11", asset_id: "", key: "", person: "" });
  // Changing what's asked closes the list; closing the list keeps what was asked.
  assert.equal(asked(withPeriod(q, "1"), TODAY).list, null);
  assert.equal(asked(withPlace(q, null), TODAY).list, null);
  assert.equal(bare(q).toString(), "period=3&at=position%3Ap1");
  assert.equal(asked(Q("list=nothing"), TODAY).list, null);
  assert.equal(asked(Q("at=nonsense"), TODAY).at, null);
});

test("two days of one's own", () => {
  const a = asked(withPeriod(Q("period=3"), "custom", { start: "2026-02-10", end: "2026-04-09" }), TODAY);
  assert.deepEqual([a.period, a.start, a.end], ["custom", "2026-02-10", "2026-04-09"]);
  assert.equal(asked(Q("from=soon&to=later"), TODAY).period, "12");
});

test("the picker lists places, then assets by the way down to them, and keeps the one chosen while it loads", () => {
  const rows = placeOptions([{ id: "l1", label: "North › Shed" }], [{ id: "p1", name: "Pump", tag: "P-1", path: ["Line"] }], null);
  assert.deepEqual(rows.map((r) => r.value ?? r.heading), ["", "Places", "location:l1", "Assets", "position:p1"]);
  assert.deepEqual([rows[4].label, rows[4].hint], ["P-1 · Pump", "Line"]);
  assert.equal(placeOptions(null, null, { kind: "position", id: "p9", name: "Fan" })[1].label, "Fan");
});

test("tiles give a share only where there's enough, and always what it's of", () => {
  const read = { figures: {
    visits, overdue: { count: 4, oldest: { days: 27 } }, work: { share: null, of: 2, value: 1 },
    downtime: { stops: 3, unplanned_stops: 2, parts: [{ key: "unplanned", value: 12.5 }, { key: "planned", value: 4 }] },
  } };
  assert.deepEqual(tiles(read).map((t) => [t.value, t.hint]), [
    ["50%", "3 of 6 visits"], ["4", "Oldest 27 days late"], ["Not enough yet", "1 of 2 work orders"], ["12.5 h", "From 2 stops"]]);
  read.figures.visits = { ...visits, share: 0.996, of: 250, value: 249 };
  read.figures.overdue = { count: 0, oldest: null };
  read.figures.work = { share: null, of: 0, value: 0 };
  assert.deepEqual(tiles(read).slice(0, 3).map((t) => [t.value, t.hint]), [[">99%", "249 of 250 visits"], ["0", "As of today"], ["None", "No work orders closed"]]);
});

test("a figure's parts: a share of the whole only for the ones in it, and the odd ones only when there are any", () => {
  assert.deepEqual(partRows(visits).map((r) => [r.key, r.text, r.share]), [
    ["on_time", "3", "50%"], ["late", "1", "17%"], ["deferred", "2", "33%"], ["skipped", "0", "0%"], ["waiting", "2", ""]]);
  assert.deepEqual(partRows({ ...visits, share: null }).map((r) => r.share), ["", "", "", "", ""]);
  assert.deepEqual(partRows(cost).map((r) => r.text), ["$320", "$70.50", "$212"]);
  assert.equal(answerText(cost), "$603 in all.");
  assert.equal(answerText(visits), visits.answer);
});

test("money in the server's own sentences has the workspace's symbol; nothing else does", () => {
  assert.equal(moneySaid("cost", "1,500 so far on 2 work orders still open isn't in here."), "$1,500 so far on 2 work orders still open isn't in here.");
  assert.equal(moneySaid("cost", "40 of it is consumables, which aren't in a work order's own total."), "$40 of it is consumables, which aren't in a work order's own total.");
  assert.equal(moneySaid("cost", "3 h have no rate, so they add nothing."), "3 h have no rate, so they add nothing.");
  assert.equal(answerText({ key: "parts", answer: "8 different parts on 69 work orders, 7,118 in all." }), "8 different parts on 69 work orders, $7,118 in all.");
  assert.equal(answerText({ key: "repair", answer: "Not enough yet: 1 repair, 2 h in all." }), "Not enough yet: 1 repair, 2 h in all.");
});

test("amounts read in their own unit", () => {
  assert.equal(amountText("downtime", "planned", 3.25), "3.25 h");
  assert.equal(amountText("repair", "days", 1), "1 day");
  assert.equal(amountText("repair", "hours", 6), "6 h");
  assert.equal(amountText("parts", "quantity", 2.5), "2.5");
  assert.equal(money(12400), "$12,400");
});

test("each month's numbers are written over its bar, and the parts differ in fill as well as colour", () => {
  const c = monthChart(visits, months(3));
  const bars = c.data.filter((t) => t.type === "bar");
  assert.deepEqual(bars.map((b) => b.name), ["On time", "Late", "Deferred past its original window"]); // no empty Skipped
  assert.deepEqual(bars[0].y, [null, 1, 2]);
  assert.equal(new Set(bars.map((b) => b.marker.pattern?.shape || "")).size, bars.length);
  const text = c.data.find((t) => t.mode === "text");
  assert.deepEqual(text.text, ["", "1/4", "2/2"]); // what's still inside its window isn't in it
  assert.deepEqual(text.y, [0, 4, 2]);
  assert.match(c.caption, /done on time \/ due/);
  assert.deepEqual(monthChart(cost, months(2)).data.at(-1).text, ["", "$603"]);
});

test("on a phone the months run down the side; one month, or none with anything, draws no chart", () => {
  const c = monthChart(visits, months(12), { phone: true });
  assert.equal(c.data[0].orientation, "h");
  assert.equal(c.layout.yaxis.autorange, "reversed");
  assert.equal(monthChart(visits, months(1)), null);
  assert.equal(monthChart({ ...visits, months: {} }, months(12)), null);
  assert.equal(monthChart({ ...visits, key: "overdue" }, months(12)), null);
  // Too many to write over: the table under it has them.
  assert.equal(monthChart(visits, months(24)).data.some((t) => t.mode === "text"), false);
});

test("a month's year shows where it's needed", () => {
  const year = months(12);
  assert.deepEqual([year[0], year[1]].map((m) => shortMonth(m, year)), ["Jan 2026", "Feb"]);
  const over = months(4).map((m, i) => ({ ...m, key: ["2025-11", "2025-12", "2026-01", "2026-02"][i], label: ["Nov 2025", "Dec 2025", "Jan 2026", "Feb 2026"][i] }));
  assert.deepEqual(over.map((m) => shortMonth(m, over)), ["Nov 2025", "Dec", "Jan 2026", "Feb"]);
  const two = months(24);
  assert.equal(new Set(two.map((m) => shortMonth(m, two))).size, 24); // a category axis: each its own name
});

test("the table by asset gives counts, not percentages, and nothing where there's nothing", () => {
  const row = {
    visits: { on_time: 5, of: 6 }, overdue: 0, work: { planned: 3, unplanned: 2, other: 4 }, repair: { repairs: 2, with_hours: 0, hours: 0 },
    downtime: { unplanned: 12.5, planned: 3 }, cost: { total: 0 },
  };
  assert.deepEqual(ASSET_COLUMNS.map((c) => c.text(row)), ["5 of 6", "", "3 of 5", "None logged", "12.5 h", ""]);
});

test("availability: a share of the time to two places, and a mean only from enough", () => {
  assert.deepEqual([null, 1, 0.99996, 0.9921, 0.9].map(upText), ["", "100%", ">99.99%", "99.21%", "90.00%"]);
  const cells = (r) => UP_COLUMNS.map((c) => c.text(r, 3));
  const pump = { availability: 0.9583, availability_unplanned: 0.975, failures: 3, mean_between: 2190.4, stopped: { unplanned: 18, planned: 12 },
    unplanned_stops: 3, mean_stopped: 6.25 };
  assert.deepEqual(cells(pump), ["95.83%", "97.50%", "3", "2,190 h", "18 h", "6.3 h"]);
  assert.deepEqual(cells({ ...pump, failures: 2, mean_between: null, unplanned_stops: 1, mean_stopped: null }).slice(2),
    ["2", "Too few to say", "18 h", "Too few to say"]);
  assert.equal(cells({ ...pump, mean_between: null })[3], "No running time"); // its operating plan has none in the period
  assert.deepEqual(cells({ availability: null, availability_unplanned: null, failures: 1, mean_between: null, stopped: { unplanned: 0, planned: 0 }, unplanned_stops: 0, mean_stopped: null }),
    ["No stops recorded", "", "1", "Too few to say", "", ""]);
  // An asset's list says how many failures, and the hours; the asset asked about isn't named twice.
  const up = { title: "Availability and failures", parts: [{ key: "failures", label: "Failures" }, { key: "unplanned", label: "Stopped, not planned" }, { key: "planned", label: "Stopped, planned" }],
    listed: [{ key: "p1", id: "p1", name: "Line" }, { key: "p2", id: "p2", name: "Pump A" }] };
  assert.equal(listCount({ figure: "availability", total: 5, adds: { failures: 3, unplanned: 18 } }, up), "5 entries · Failures 3 · Stopped, not planned 18 h");
  const read = { start: "2026-01-01", end: "2026-12-24", scope: { kind: "position", id: "p1", name: "Line" }, months: [], assets: [], figures: { availability: up } };
  assert.deepEqual(listScope({ figure: "availability", key: "p2" }, read), ["2026-01-01 to 2026-12-24", "Line", "Pump A"]);
  assert.deepEqual(listScope({ figure: "availability", key: "p1" }, read), ["2026-01-01 to 2026-12-24", "Line"]);
});

test("repairs that named no failure mode: the number opens them, and there's nothing to say of none", () => {
  const note = "2 repairs named no failure mode, so they aren't counted as failures here.";
  const x = { title: "Availability and failures", unnamed: 2, notes: ["Another note.", note], parts: [{ key: "failures", label: "Failures" }] };
  assert.deepEqual(unnamedRepairs(x), { n: "2 repairs", rest: " named no failure mode, so they aren't counted as failures here.", note });
  assert.equal(unnamedRepairs({ unnamed: 0, notes: [] }), null);
  assert.equal(unnamedRepairs({ notes: [] }), null); // another figure
  const list = { figure: "availability", part: "unnamed" };
  assert.equal(listTitle(list, { figures: { availability: x } }), "Availability and failures: Repairs with no failure mode");
  assert.equal(listCount({ ...list, total: 2, adds: { unnamed: 2 } }, x), "2 repairs");
});

test("the table by person: each column adds up, and nobody named is no table", () => {
  const people = [
    { key: "u1", name: "Ben", hours: 9.5, visits: { on_time: 2, of: 3 }, overdue: 0, closed: 1204 },
    { key: "name:acme", name: "Acme", hours: 6, visits: { on_time: 0, of: 0 }, overdue: 0, closed: 0 },
    { key: "nobody", name: "Nobody named", hours: 0, visits: { on_time: 1, of: 1 }, overdue: 2, closed: 1 }];
  assert.deepEqual(people.map((r) => PERSON_COLUMNS.map((c) => c.text(r))), [["9.5 h", "2 of 3", "", "1,204"], ["6 h", "", "", ""], ["", "1 of 1", "2", "1"]]);
  assert.deepEqual(PERSON_COLUMNS.map((c) => c.sum(people)), ["15.5 h", "3 of 4", "2", "1,205"]);
  assert.equal(hasPeople({ listed: people }), true);
  assert.equal(hasPeople({ listed: people.slice(2) }), false);
  assert.equal(hasPeople({ listed: [] }), false);
  // One person's list says whose it is, and its address opens on them.
  const q = withList(Q("period=3"), "visits", { part: "due", person: "name:acme" });
  assert.equal(asked(q, TODAY).list.person, "name:acme");
  assert.equal(bare(q).toString(), "period=3");
  const read = { start: "2026-01-01", end: "2026-12-24", scope: { kind: "all" }, months: [], assets: [], figures: { visits, people: { listed: people } } };
  assert.equal(listScope(asked(q, TODAY).list, read).at(-1), "Acme");
  assert.equal(listTitle(asked(q, TODAY).list, read), "Done on time: All that were due");
});

test("a list says what it's of, how many, and adds up only what adds up", () => {
  const read = { figures: { visits, cost } };
  assert.equal(listTitle({ figure: "visits", part: "late" }, read), "Done on time: Late");
  assert.equal(listTitle({ figure: "visits", part: "" }, read), "Done on time");
  assert.equal(listCount({ figure: "visits", total: 1 }, visits), "1 visit");
  assert.equal(listCount({ figure: "cost", total: 1200, adds: { labour: 90, parts: 0, other: 212 } }, cost), "1,200 entries · Labour $90 · Other $212");
  assert.deepEqual(amountColumns({ figure: "visits", part: null }, visits), []);
  assert.deepEqual(amountColumns({ figure: "cost", part: null }, cost).map((c) => c.key), ["labour", "parts", "other"]);
  const [labour] = amountColumns({ figure: "cost", part: "labour" }, cost);
  assert.deepEqual([labour.text(240), labour.text(undefined)], ["$240", ""]);
});

test("under a list's title: the month opened or the days, the place, and the asset, reason or part", () => {
  const read = {
    start: "2026-01-01", end: "2026-12-24", today: "2026-12-24", scope: { kind: "position", id: "p1", name: "Line" }, months: months(12),
    assets: [{ id: "p1", name: "Line" }, { id: "p2", name: "Pump A" }],
    figures: { visits, overdue: {}, deferred: { reasons: [{ key: "no access", reason: "No access" }] }, parts: { listed: [{ key: "k1", name: "Seal" }] } },
  };
  assert.deepEqual(listScope({ figure: "visits" }, read), ["2026-01-01 to 2026-12-24", "Line"]);
  assert.deepEqual(listScope({ figure: "visits", month: "2026-11", asset_id: "p2" }, read), ["Nov 2026", "Line", "Pump A"]);
  assert.deepEqual(listScope({ figure: "visits", asset_id: "p1" }, read), ["2026-01-01 to 2026-12-24", "Line"]);
  assert.deepEqual(listScope({ figure: "overdue" }, { ...read, scope: { kind: "all", id: "", name: "Everything" } }), ["As of 2026-12-24"]);
  assert.equal(listScope({ figure: "deferred", key: "no access" }, read).at(-1), "No access");
  assert.equal(listScope({ figure: "parts", key: "k1" }, read).at(-1), "Seal");
});

test("what happened to a row, in a line", () => {
  const day = (d) => `<${d}>`;
  assert.equal(rowText({ outcome: "late", done_on: "2026-10-15", days_late: 3, text: "On time until 12 Oct 2026" }, day),
    "Done <2026-10-15>, 3 days late. On time until 12 Oct 2026");
  assert.equal(rowText({ outcome: "deferred", done_on: null, days_late: 1, text: "Deferred to 20 Sep 2026: Waiting for a part" }, day),
    "Not done yet. Deferred to 20 Sep 2026: Waiting for a part");
  assert.equal(rowText({ outcome: "deferred", done_on: "2026-09-18", days_late: 6, text: "Deferred to 20 Sep 2026: Waiting for a part" }, day),
    "Done <2026-09-18>, 6 days past its window. Deferred to 20 Sep 2026: Waiting for a part");
  assert.equal(rowText({ outcome: "skipped", done_on: null, days_late: 0, text: "Skipped: Not needed" }, day), "Not needed");
  assert.equal(rowText({ text: "Corrective" }, day), "Corrective");
});
