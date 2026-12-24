// Run with: node --test src/
import { test } from "node:test";
import assert from "node:assert/strict";
import { axisText, chartCsvRows, chartSeries, chartTables, evenRows, isPaper, keyMove, plain, pointWords, readable } from "./chartNumbers.js";
import { band, bandPair, dataPoints, fitLine, referenceLine } from "./plotTheme.js";

const LAYOUT = { xaxis: { title: { text: "Time (hours)" } }, yaxis: { title: { text: "Reliability, R(t)" }, tickformat: ".0%" } };
const X = [0, 1000, 2000];

test("a curve with its band is one table: the values, the curve, and the band's two ends", () => {
  const data = [...bandPair(X, [0.9, 0.7, 0.4], [1, 0.9, 0.8], { name: "90% two-sided" }), fitLine({ x: X, y: [1, 0.8123, 0.6], name: "Pump" })];
  const [t, ...more] = chartTables(data, LAYOUT);
  assert.equal(more.length, 0);
  assert.deepEqual(t.head, [{ name: "Time (hours)", sub: undefined }, { name: "90% two-sided", sub: "lower" },
    { name: "90% two-sided", sub: "upper" }, { name: "Pump", sub: undefined }]);
  assert.deepEqual(t.rows[1], ["1,000", "70%", "90%", "81.23%"]);
  assert.deepEqual(t.raw[1], [1000, 0.7, 0.9, 0.8123]);
});

test("a band drawn as a closed outline has a lower and an upper end too", () => {
  const outline = band({ x: [...X, ...[...X].reverse()], y: [1, 0.9, 0.8, 0.4, 0.7, 0.9], name: "90% CI" });
  const [s] = chartSeries([outline], LAYOUT);
  assert.deepEqual([s.lower, s.upper], [[0.9, 0.7, 0.4], [1, 0.9, 0.8]]);
});

test("only the tags a chart draws are taken out of its words, so a name keeps its < and >", () => {
  assert.equal(plain('<b>Pump</b> A<br>seal, <span style="color:red">H<sub>2</sub>S</span>'), "Pump A seal, H2S");
  for (const name of ["Stress <50 MPa, age >10", "R(t) < 0.9", "<25 °C and >40 °C"]) assert.equal(plain({ text: name }), name);
});

test("points at other values than the curve's get a table of their own", () => {
  const tables = chartTables([fitLine({ x: X, y: [1, 0.8, 0.6], name: "Fit" }), dataPoints({ x: [400, 900], y: [0.9, 0.85], name: "Data" })], LAYOUT);
  assert.deepEqual(tables.map((t) => [t.name, t.rows.length]), [["Fit", 3], ["Data", 2]]);
  const csv = chartCsvRows(tables);
  assert.deepEqual(csv[0], ["Fit"]);
  assert.deepEqual(csv[1], ["Time (hours)", "Fit"]);
  assert.deepEqual(csv.at(-1), [900, 0.85]);
});

test("probability paper is read from the words a point shows, never from its transformed place", () => {
  const paper = { xaxis: { title: { text: "Hours" }, tickvals: [2.3, 4.6], ticktext: ["10", "100"] },
                  yaxis: { title: { text: "Unreliability, F(t)" }, tickvals: [-2, 0], ticktext: ["10%", "63%"] } };
  assert.equal(isPaper(paper.xaxis), true);
  const data = [fitLine({ x: [2.3, 4.6], y: [-2, 0], name: "Fit" }),
                dataPoints({ x: [2.9], y: [-1], text: ["18 hours · 25% failed"], name: "Data" })];
  const lines = readable(chartSeries(data, paper));
  assert.deepEqual(lines.map((s) => s.name), ["Data"]); // the curve has no words, so nothing is made up for it
  assert.equal(pointWords(lines[0], 0, paper), "Data. 18 hours · 25% failed");
  const [table] = chartTables(data, paper);
  assert.deepEqual(table.head.map((h) => h.name), ["Hours", "Data"]);
  assert.deepEqual(table.rows, [["18 hours", "25% failed"]]);
});

test("marks labelled with their own values aren't probability paper", () => {
  assert.equal(isPaper({ tickvals: [1000, 2000], ticktext: ["1,000", "2,000"] }), false);
  assert.equal(isPaper({ tickvals: [0.1, 0.5], ticktext: ["10%", "50%"] }), false);
  assert.equal(isPaper({ tickvals: [0, 1], ticktext: ["Pump", "Motor"] }), false);
  assert.equal(axisText(1, { tickvals: [0, 1], ticktext: ["Pump", "Motor"] }), "Motor");
});

test("a point is said with its axes' names, a share as a percentage and a date day first", () => {
  const [s] = readable(chartSeries([fitLine({ x: X, y: [1, 0.8123, 0.6], name: "Pump" })], LAYOUT));
  assert.equal(pointWords(s, 1, LAYOUT), "Pump. Time (hours): 1,000. Reliability, R(t): 81.23%");
  assert.equal(axisText("2026-11-01", {}), "1 Nov 2026");
});

test("guide lines, bands, hidden lines and labels aren't stops for the keys", () => {
  const data = [referenceLine({ x: [0, 2000], y: [0.5, 0.5], name: "Target" }), ...bandPair(X, [0, 0, 0], [1, 1, 1], { name: "Band" }),
    fitLine({ x: X, y: [1, null, 0.6], name: "Pump" }), fitLine({ x: X, y: X, name: "Off", visible: "legendonly" })];
  const lines = readable(chartSeries(data, LAYOUT));
  assert.deepEqual(lines.map((s) => [s.name, s.at, s.curve]), [["Pump", [0, 2], 3]]);
  // The target is still a column of its own in the table.
  assert.ok(chartTables(data, LAYOUT).some((t) => t.head.some((h) => h.name === "Target")));
});

test("bars on their side are read name first", () => {
  const layout = { xaxis: { title: { text: "Share" } }, yaxis: { type: "category" } };
  const data = [{ type: "bar", orientation: "h", x: [3, 1], y: ["Pump", "Motor"], name: "Causes" }];
  const [s] = readable(chartSeries(data, layout));
  assert.equal(pointWords(s, 0, layout), "Causes. Pump. Share: 3");
  assert.deepEqual(chartTables(data, layout)[0].rows, [["Pump", "3"], ["Motor", "1"]]);
});

test("the keys go along a line, to its ends and to another line at the same place", () => {
  const lines = [{ at: [0, 1, 2, 3, 4] }, { at: [0, 1, 2] }];
  assert.deepEqual(keyMove("ArrowRight", null, lines), { line: 0, step: 0 });
  assert.deepEqual(keyMove("ArrowRight", { line: 0, step: 4 }, lines), { line: 0, step: 4 });
  assert.deepEqual(keyMove("End", { line: 0, step: 1 }, lines), { line: 0, step: 4 });
  assert.deepEqual(keyMove("ArrowDown", { line: 0, step: 4 }, lines), { line: 1, step: 2 });
  assert.deepEqual(keyMove("ArrowUp", { line: 0, step: 0 }, lines), { line: 1, step: 0 });
  assert.equal(keyMove("a", null, lines), null);
  assert.equal(keyMove("ArrowRight", null, []), null);
});

test("a long table shows an even pick that keeps both ends", () => {
  const rows = Array.from({ length: 201 }, (_, i) => [i]);
  const shown = evenRows(rows, 11);
  assert.deepEqual([shown.length, shown[0], shown[5], shown[10]], [11, [0], [100], [200]]);
  assert.equal(evenRows(rows.slice(0, 5), 11).length, 5);
});

test("a chart whose drawn numbers aren't its own gives them: a bar on a date axis is in hours, not milliseconds", () => {
  const from = "2026-02-03T08:00:00.000Z";
  const to = "2026-02-05T14:00:00.000Z";
  const data = [{ type: "bar", orientation: "h", name: "Unplanned outage", y: ["Compressor A"], base: [from], x: [194400000],
    meta: { columns: [{ name: "Block", cells: ["Compressor A"] }, { name: "Start", cells: [from] }, { name: "End", cells: [to] }, { name: "Down (hours)", cells: [54] }] } }];
  const layout = { xaxis: { type: "date" }, yaxis: {} };
  const [t] = chartTables(data, layout);
  assert.deepEqual(t.head.map((h) => h.name), ["Block", "Start", "End", "Down (hours)"]);
  assert.deepEqual(t.rows, [["Compressor A", "3 Feb 2026, 08:00", "5 Feb 2026, 14:00", "54"]]);
  assert.deepEqual(t.raw, [["Compressor A", "2026-02-03 08:00", "2026-02-05 14:00", 54]]);
  assert.equal(pointWords(readable(chartSeries(data, layout))[0], 0, layout),
    "Unplanned outage. Block: Compressor A. Start: 3 Feb 2026, 08:00. End: 5 Feb 2026, 14:00. Down (hours): 54");
});

test("probability paper with its numbers gives them as numbers, the unit in the heading", () => {
  const paper = { xaxis: { title: { text: "Time (hours)" }, tickvals: [2.3], ticktext: ["10"] }, yaxis: { title: { text: "F(t)" }, tickvals: [-2], ticktext: ["10%"] } };
  const data = [dataPoints({ x: [5.7], y: [-1], text: ["312 hours \u00b7 5.41% failed"], name: "Data",
    meta: { columns: [{ name: "Time (hours)", cells: [312] }, { name: "Data", sub: "fraction failed", cells: [0.054054], tickformat: ".1%" }] } })];
  const tables = chartTables(data, paper);
  assert.deepEqual(chartCsvRows(tables), [["Time (hours)", "Data, fraction failed"], [312, 0.054054]]);
  assert.deepEqual(tables[0].rows, [["312", "5.405%"]]);
  assert.equal(pointWords(readable(chartSeries(data, paper))[0], 0, paper), "Data. 312 hours \u00b7 5.41% failed");
});

test("a column of dates or names has a heading, with no title on the axis too", () => {
  const [line] = chartTables([fitLine({ x: ["2026-01-01", "2026-02-01"], y: [1, 2], name: "Use" })], {});
  assert.equal(line.head[0].name, "Date");
  const [bars] = chartTables([{ type: "bar", orientation: "h", x: [3], y: ["Pump"], name: "Causes" }], {});
  assert.deepEqual(bars.head.map((h) => h.name), ["Name", "Causes"]);
});
