import test from "node:test";
import assert from "node:assert/strict";
import {
  DEFAULT_RANKING, GROUP_BY, tickLabels, RANK_BY, VIEWS, groupHeading, paretoSeries, rangeText, rankingCsv, rankingParams, reportsFilter,
  totalsLine, rankingAddress, rankingAsked, viewAsked, rankTest,
} from "./failureRanking.js";
import { queryParams } from "./failureReports.js";

test("the History tab switches between Reports and Ranking", () => {
  assert.deepEqual(VIEWS.map((v) => v.label), ["Reports", "Ranking", "Downtime"]);
  assert.deepEqual(RANK_BY.map((v) => v.value), ["failures", "rate", "downtime", "cost"]);
  assert.deepEqual(GROUP_BY.map((v) => v.value), ["position", "part", "failure_mode"]);
});

test("the query: last 12 months by default; dates only with a range", () => {
  assert.deepEqual(rankingParams("p1"), { position_id: "p1", group_by: "position", rank_by: "failures", window: "12m" });
  assert.deepEqual(rankingParams("p1", { ...DEFAULT_RANKING, rank_by: "rate", group_by: "part", window: "12m", since: "2025-01-01" }),
    { position_id: "p1", group_by: "part", rank_by: "rate", window: "12m" });
  assert.deepEqual(rankingParams("p1", { window: "range", since: "2025-01-01", until: "2025-06-30" }),
    { position_id: "p1", group_by: "position", rank_by: "failures", window: "range", since: "2025-01-01", until: "2025-06-30" });
});

test("headings, ranges and the totals line", () => {
  assert.equal(groupHeading("position", "design"), "Unit");
  assert.equal(groupHeading("position", "position"), "Position");
  assert.equal(groupHeading("failure_mode"), "Failure mode");
  assert.equal(rangeText({ value: 2.5, lower: 1.0888, upper: 4.934 }), "1.09–4.93 · 90% two-sided");
  assert.equal(totalsLine({ failures: 7, no_fault_found: 1, hours: 4800, rate_per_1000h: { value: 1.458, lower: 0.68, upper: 2.75 } }),
    "7 failures · 1 no fault found · 4,800 operating hours · 1.46 (0.68 to 2.75, 90% two-sided) per 1,000 h");
});

test("Open in › Failure reports filters by mode or part, with the window; a position opens its node", () => {
  const win = { since: "2025-01-01", until: "2025-04-10" };
  assert.deepEqual(reportsFilter({ filter: { failure_mode_id: "fm1" } }, win),
    { status: "all", failure_mode_id: "fm1", part_id: "", since: "2025-01-01", until: "2025-04-10" });
  assert.equal(reportsFilter({ filter: { position_id: "p2" } }, win), null);
  assert.equal(reportsFilter({ filter: {} }, win), null);
  const q = queryParams({ status: "all", part_id: "pt1" }, { position_id: "p1" });
  assert.equal(q.part_id, "pt1");
});

test("the Pareto series and the CSV", () => {
  const data = { group_by: "position", rank_by: "failures", scope: { kind: "position" }, rows: [
    { name: "A", rank: 1, failures: 6, no_fault_found: 1, hours: 2400, value: 6, cumulative_share: 6 / 7, share: 6 / 7,
      rate_per_1000h: { value: 2.5, lower: 1.09, upper: 4.93 }, expected: 3.5, p_value: 0.142, sentence: "6 failures…" },
    { name: "B", rank: 2, failures: 1, no_fault_found: 0, hours: 2400, value: 1, cumulative_share: 1, share: 1 / 7 },
    { name: "C", rank: 3, failures: 0, value: 0, cumulative_share: 1 },
  ] };
  const s = paretoSeries(data);
  assert.deepEqual(s.x, ["A", "B"]);
  assert.deepEqual(s.y, [6, 1]);
  assert.equal(Math.round(s.cumulative[0]), 86);
  const csv = rankingCsv(data);
  assert.equal(csv[0][0], "Position");
  assert.deepEqual(csv[1].slice(0, 6), ["A", 1, 6, 1, 2400, 2.5]);
  assert.equal(csv.length, 4);
  assert.equal(csv[0].at(-1), "Test");
});

test("a row's test against the pooled rate is a label, never a verdict", () => {
  assert.equal(rankTest({ expected: 3.5, p_value: 0.142, direction: "more" }),
    "Poisson test against the pooled rate (this many or more): p = 0.14");
  assert.equal(rankTest({ expected: 9, p_value: 0.0004, direction: "fewer" }),
    "Poisson test against the pooled rate (this few or fewer): p < 0.001");
  assert.match(rankTest({ expected: 1, p_value: 0.5, direction: "more", too_few: true }), /fewer than 3 failures/);
  assert.equal(rankTest({ expected: null }), "No operating hours: no rate or expected count");
});

test("chart labels drop the words every name starts with, then fit", () => {
  assert.deepEqual(tickLabels(["Power module on today's plan (serial 1)", "Power module on the RCM plan"]),
    ["today's plan (serial …", "the RCM plan"]);
  assert.deepEqual(tickLabels(["Generator belt worn or cracked", "Muffler cracked"]), ["Generator belt worn o…", "Muffler cracked"]);
  assert.deepEqual(tickLabels(["Only one name here"]), ["Only one name here"]);
});

test("the History tab opens on what the address asks for", () => {
  assert.equal(viewAsked("?fview=ranking"), "ranking");
  assert.equal(viewAsked("?fview=downtime"), "downtime");
  assert.equal(viewAsked("?fview=bogus"), "reports");
  assert.equal(viewAsked(""), "reports");
  assert.deepEqual(rankingAsked(""), DEFAULT_RANKING);
  assert.equal(rankingAsked("?group=mode").group_by, "failure_mode");
  assert.equal(rankingAsked("?group=part&rank=cost&window=all").rank_by, "cost");
  assert.equal(rankingAsked("?group=part&rank=cost&window=all").window, "all");
  assert.equal(rankingAsked("?window=range").window, "12m");
  assert.equal(rankingAsked("?rank=nope").rank_by, "failures");
});

test("the ranking's choices are in the address, dates and all, and the usual ones aren't", () => {
  const opts = { ...DEFAULT_RANKING, group_by: "part", window: "range", since: "2026-01-01", until: "2026-12-31" };
  const q = rankingAddress("sel=p1&tab=history&fview=ranking&window=all", opts).toString();
  assert.equal(q, "sel=p1&tab=history&fview=ranking&window=range&group=part&since=2026-01-01&until=2026-12-31");
  assert.deepEqual(rankingAsked(q), opts);
  assert.equal(rankingAddress(q, DEFAULT_RANKING).toString(), "sel=p1&tab=history&fview=ranking");
  assert.deepEqual(rankingAsked("window=range&since=last-week"), DEFAULT_RANKING); // no dates to go by
});

test("failures counted with no report are said beside those reported", () => {
  assert.equal(totalsLine({ failures: 6, reports: 4, logged: 2 }), "6 failures (4 reported, 2 with no report)");
  assert.equal(totalsLine({ failures: 4, reports: 4, logged: 0 }), "4 failures");
});
