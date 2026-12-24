// Run with: node --test src/
// The chart theme: where the download buttons go when a legend reaches their corner.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readStyles } from "./styles/chain.js";
import {
  DOWNLOAD_OVER, DOWNLOAD_ROW, MIN_PLOT_AREA, PLOTLY_HEIGHT, chartName, downloadCorner, lineReachesCorner, logTicks, minPlotSize, ownHeight, probabilityHoverText, lineDash, reachesCorner, seriesDash, seriesSymbol, shorterBy, strokeBox, themedLayout, wrapTitle,
} from "./plotTheme.js";

const box = (left, top, width, height = 14) => ({ left, top, right: left + width, bottom: top + height });
// A chart 800 px wide at (100, 50); the buttons, with their clear space, 117 px.
const chart = { left: 100, top: 50, right: 900, bottom: 450 };
const corner = downloadCorner(chart, 117);

test("the buttons' corner is the chart's top right", () => {
  assert.deepEqual(corner, { left: 783, right: 900, top: 50, bottom: 50 + DOWNLOAD_OVER });
});

test("a short legend leaves the corner clear", () => {
  // One to three entries from the plot's left edge, ending well short of the buttons.
  assert.equal(reachesCorner(corner, [box(190, 55, 80)]), false);
  assert.equal(reachesCorner(corner, [box(190, 55, 80), box(310, 55, 80), box(430, 55, 120)]), false);
  // No legend at all.
  assert.equal(reachesCorner(corner, []), false);
});

test("a legend whose last entry runs under the buttons reaches the corner", () => {
  const row = [box(190, 55, 180), box(410, 55, 180), box(630, 55, 180)];
  assert.equal(reachesCorner(corner, row), true);
  // Six entries on two rows: the first row reaches it, whatever the second does.
  assert.equal(reachesCorner(corner, [...row, box(190, 74, 180), box(410, 74, 180), box(630, 74, 100)]), true);
});

test("a second legend row reaches the corner only while it is as high as the buttons", () => {
  // The buttons are 32 px tall: a row starting 24 px down is under their lower edge.
  assert.equal(reachesCorner(corner, [box(700, 74, 150)]), true);
  assert.equal(reachesCorner(corner, [box(700, 50 + DOWNLOAD_OVER, 150)]), false);
});

test("a legend inside the plot's top right corner counts too", () => {
  assert.equal(reachesCorner(corner, [box(800, 71, 84)]), true);
  // Lower down the plot, or at its left, it doesn't.
  assert.equal(reachesCorner(corner, [box(800, 300, 84)]), false);
  assert.equal(reachesCorner(corner, [box(190, 71, 84)]), false);
});

test("text that only touches the corner's edge, or isn't drawn, doesn't count", () => {
  assert.equal(reachesCorner(corner, [box(683, 55, 100)]), false);
  assert.equal(reachesCorner(corner, [{ left: 0, right: 0, top: 0, bottom: 0 }]), false);
  assert.equal(reachesCorner(corner, [box(800, 55, 0)]), false);
});

test("a tall bar, a level line and an error bar with no caps reach the corner; the rest of the chart doesn't", () => {
  // The last bar of a chart with no legend, its top 16 px down: the buttons were drawn over it.
  assert.equal(reachesCorner(corner, [box(820, 66, 40, 300)].map(strokeBox)), true);
  assert.equal(reachesCorner(corner, [box(200, 66, 40, 300), box(820, 120, 40, 246)].map(strokeBox)), false);
  // What's drawn as a stroke alone has a box with no height, or no width.
  assert.equal(reachesCorner(corner, [box(790, 60, 90, 0)].map(strokeBox)), true);
  assert.equal(reachesCorner(corner, [box(840, 55, 0, 90)].map(strokeBox)), true);
  assert.equal(reachesCorner(corner, [box(840, 55, 0, 0)].map(strokeBox)), false); // not drawn
});

test("a line reaches the corner where it runs, not where its box does", () => {
  const line = (points) => {
    const [a, b] = points;
    const length = Math.hypot(b.x - a.x, b.y - a.y);
    return [length, (at) => ({ x: a.x + ((b.x - a.x) * at) / length, y: a.y + ((b.y - a.y) * at) / length })];
  };
  // Rising to the top right: its end is under the buttons. Falling from the top left: only its box is.
  assert.equal(lineReachesCorner(corner, ...line([{ x: 150, y: 400 }, { x: 890, y: 66 }])), true);
  assert.equal(lineReachesCorner(corner, ...line([{ x: 150, y: 66 }, { x: 890, y: 400 }])), false);
  assert.equal(lineReachesCorner(corner, 0, () => ({ x: 890, y: 60 })), false);
});

test("names up the side stand clear of a mark at 0; numbers keep their place", () => {
  assert.equal(themedLayout({ yaxis: { type: "category" } }).yaxis.ticklabelstandoff, 8);
  assert.equal(themedLayout({ yaxis: { type: "category", ticklabelstandoff: 0 } }).yaxis.ticklabelstandoff, 0);
  assert.equal(themedLayout({ yaxis: {} }).yaxis.ticklabelstandoff, undefined);
  assert.equal(themedLayout({ xaxis: { type: "category" } }).yaxis.ticklabelstandoff, undefined);
});

test("the answer doesn't change when the chart moves down by the buttons' row", () => {
  // Legend text and the chart move together, so the row coming can't undo itself.
  const row = [box(190, 55, 180), box(410, 55, 180), box(630, 55, 180)];
  const down = (b) => ({ ...b, top: b.top + DOWNLOAD_ROW, bottom: b.bottom + DOWNLOAD_ROW });
  assert.equal(reachesCorner(downloadCorner(down(chart), 117), row.map(down)), reachesCorner(corner, row));
});

test("a chart with a height of its own gives the buttons' row its height", () => {
  assert.equal(shorterBy({ height: 320 }).height, 320 - DOWNLOAD_ROW);
  assert.equal(shorterBy({ height: 320 }, 10).height, 310);
  // Plotly's own height when the chart sets none.
  assert.equal(shorterBy({}).height, PLOTLY_HEIGHT - DOWNLOAD_ROW);
  assert.equal(shorterBy(undefined).height, PLOTLY_HEIGHT - DOWNLOAD_ROW);
  assert.equal(shorterBy({ height: 10 }).height, 0);
  // The rest of the layout is kept, and the caller's object left alone.
  const layout = { height: 300, showlegend: true, xaxis: { title: { text: "Hours" } } };
  const out = shorterBy(layout);
  assert.deepEqual(out, { ...layout, height: 300 - DOWNLOAD_ROW });
  assert.equal(layout.height, 300);
  assert.equal(themedLayout(out).height, 300 - DOWNLOAD_ROW);
});

test("a chart's box is as tall as its layout, with or without the row", () => {
  // Plot.jsx sets this on the chart's box, so a window resize (when Plotly
  // reads the box, not the layout) leaves the chart the height it was.
  assert.equal(ownHeight({ height: 440 }), 440);
  assert.equal(ownHeight({ height: 440 }, DOWNLOAD_ROW), shorterBy({ height: 440 }).height);
  assert.equal(ownHeight({}), PLOTLY_HEIGHT);
  assert.equal(ownHeight(undefined), PLOTLY_HEIGHT);
  assert.equal(ownHeight({ height: undefined }, DOWNLOAD_ROW), PLOTLY_HEIGHT - DOWNLOAD_ROW);
  assert.equal(ownHeight({ height: 10 }, DOWNLOAD_ROW), 0);
});

test("the row's height in the stylesheet matches the chart component's", () => {
  // Plot.jsx draws the chart DOWNLOAD_ROW shorter; the shared stylesheet (styles/) gives the row that height.
  const css = readStyles();
  const rules = css.split("\n").filter((line) => line.includes(".plot-dl-own"));
  assert.ok(rules.length >= 3, "the .plot-dl-own rules are in the shared stylesheet (styles/)");
  for (const rule of rules.filter((line) => line.includes("{"))) {
    // In px, or as the space token of that size (space-N is N x 4px).
    assert.match(rule, new RegExp(`:\\s*(${DOWNLOAD_ROW}px|var\\(--space-${DOWNLOAD_ROW / 4}\\));`), rule);
  }
  // The buttons over the chart are DOWNLOAD_OVER tall (control-md, 32px).
  assert.equal(DOWNLOAD_OVER, 32);
  assert.match(css, /\.plot-dl-btn \{\s*height: var\(--control-md\);/);
});

// A pane squeezed to 20 px for a moment (desktop -> phone width with the RBD
// Calculator open) gave Plotly a 2 px plot area and axis titles at y = -Infinity.
// The chart's least size keeps its margins plus a real plot area.
test("minPlotSize: a squeezed box still leaves the chart a plot area", () => {
  const layout = themedLayout({ height: 440 }, { narrow: true });
  const least = minPlotSize(layout);
  const squeezed = 20;
  const drawn = Math.max(squeezed, least.width);
  const { l, r, t, b } = layout.margin;
  assert.equal(least.width, l + r + MIN_PLOT_AREA);
  assert.equal(least.height, t + b + MIN_PLOT_AREA);
  assert.ok(squeezed - l - r <= 0, "the bad input: no room at all inside the margins");
  assert.ok(drawn - l - r >= MIN_PLOT_AREA);
  // Every number is finite, even for a layout with no or odd margins.
  for (const lay of [undefined, {}, { margin: { l: -5, r: NaN, t: Infinity } }, { margin: { l: 8 } }]) {
    const m = minPlotSize(lay);
    assert.ok(Number.isFinite(m.width) && Number.isFinite(m.height) && m.width >= MIN_PLOT_AREA && m.height >= MIN_PLOT_AREA);
  }
});

test("a log axis labels values under 1 in full: 0.4, not 4", () => {
  // Hazard ratios from 0.44 to 3.0 (North 0.59, dusty 2.28).
  const t = logTicks(0.37, 3.6);
  assert.ok(t.tickvals.length >= 3 && t.tickvals.length <= 9);
  assert.ok(t.ticktext.includes("1"));
  t.tickvals.filter((v) => v < 1).forEach((v) => assert.ok(t.ticktext[t.tickvals.indexOf(v)].startsWith("0."), `${v}`));
  assert.ok(!t.ticktext.some((s) => /^[2-9]$/.test(s) && Number(s) < 1));
  // Every label is its own value.
  t.tickvals.forEach((v, i) => assert.equal(Number(t.ticktext[i]), v));
  // Above 1 too: a time ratio of 1.32 sits between labelled ticks.
  assert.deepEqual(logTicks(0.45, 1.7).ticktext, ["0.5", "0.6", "0.7", "0.8", "0.9", "1", "1.2", "1.5"]);
  // A short span: 0.6 to 0.95 gets each tenth.
  assert.deepEqual(logTicks(0.55, 0.97).ticktext, ["0.6", "0.7", "0.8", "0.9"]);
  // A wide span thins to powers of ten (and their 2s and 5s while they fit).
  const wide = logTicks(0.01, 1000);
  assert.ok(wide.tickvals.length <= 9);
  assert.ok(wide.ticktext.includes("0.01") && wide.ticktext.includes("1,000"));
  // A very short span gets evenly spaced ticks.
  const narrow = logTicks(0.97, 1.04);
  assert.ok(narrow.tickvals.length >= 3);
  narrow.tickvals.forEach((v, i) => assert.equal(Number(narrow.ticktext[i]), v));
  assert.equal(logTicks(0, 2), null);
});

test("a probability plot's hover reads in the axes' units, not paper coordinates", () => {
  assert.deepEqual(probabilityHoverText([812.4382, 1240.019], [0.0566, 0.38123], "hours"),
    ["812.4 hours · 5.66% failed", "1,240 hours · 38.1% failed"]);
  // No raw values, or a mismatch: no hover text (the trace then shows none).
  assert.equal(probabilityHoverText(undefined, [0.1], "hours"), null);
  assert.equal(probabilityHoverText([1, 2], [0.1], "hours"), null);
});

test("tokens read at runtime: a colour at an opacity, and the legend's ground", async () => {
  const { legendBg, token, withAlpha } = await import("./plotTheme.js");
  assert.equal(withAlpha("#ffffff", 0.85), "rgba(255, 255, 255, 0.85)");
  assert.equal(withAlpha("#fff", 0.5), "rgba(255, 255, 255, 0.5)");
  assert.equal(withAlpha("rgb(27, 25, 21)", 0.2), "rgba(27, 25, 21, 0.2)");
  assert.equal(withAlpha("rgba(27 25 21 / 0.7)", 0.2), "rgba(27, 25, 21, 0.2)");
  // Outside a browser the fallback stands in (the surface: white).
  assert.equal(token("--bg-surface", "#ffffff"), "#ffffff");
  assert.equal(legendBg(), "rgba(255, 255, 255, 0.85)");
  assert.equal(legendBg(0.8), "rgba(255, 255, 255, 0.8)");
});

// ---- Reset zoom ----
import { axisRanges, resetZoomUpdate, zoomedAxes } from "./plotTheme.js";

test("a chart as drawn is not zoomed", () => {
  const drawn = { xaxis: { title: "Hours" }, yaxis: { range: [0, 1] } };
  const initial = axisRanges(drawn);
  // Plotly fills in the autoranged x-axis's range but leaves autorange on.
  const now = { xaxis: { range: [0, 120], autorange: true }, yaxis: { range: [0, 1], autorange: false } };
  assert.deepEqual(zoomedAxes(now, initial), []);
});

test("zooming either axis is seen, and reset puts each back as drawn", () => {
  const drawn = { xaxis: { title: "Hours" }, yaxis: { range: [0, 1] }, legend: {} };
  const initial = axisRanges(drawn);
  // Plotly writes the zoom into the very layout it was given: the snapshot must not move.
  drawn.yaxis.range = [0.2, 0.4];
  const now = { xaxis: { range: [10, 40], autorange: false }, yaxis: drawn.yaxis };
  const axes = zoomedAxes(now, initial);
  assert.deepEqual(axes, ["xaxis", "yaxis"]);
  assert.deepEqual(resetZoomUpdate(axes, initial), {
    "xaxis.autorange": true, "yaxis.range": [0, 1], "yaxis.autorange": false,
  });
});

test("a second axis and a reversed one reset to how they were drawn", () => {
  const initial = axisRanges({ yaxis2: { autorange: "reversed" } });
  const axes = zoomedAxes({ yaxis2: { range: [5, 1], autorange: false } }, initial);
  assert.deepEqual(axes, ["yaxis2"]);
  assert.deepEqual(resetZoomUpdate(axes, initial), { "yaxis2.autorange": "reversed" });
});

test("date ranges compare as text", () => {
  const initial = axisRanges({ xaxis: { range: ["2026-01-01", "2026-12-31"] } });
  assert.deepEqual(zoomedAxes({ xaxis: { range: ["2026-01-01", "2026-12-31"], autorange: false } }, initial), []);
  assert.deepEqual(zoomedAxes({ xaxis: { range: ["2026-03-01", "2026-04-01"], autorange: false } }, initial), ["xaxis"]);
});

test("an axis of tiny values gets 3 significant figures in powers of ten (FSE-J06)", async () => {
  const { smallValueAxes } = await import("./plotTheme.js");
  const data = [{ x: [0, 1, 2], y: [0, 4.005e-7, 8.005e-7] }];
  const out = smallValueAxes({ yaxis: { title: { text: "Probability" } } }, data);
  assert.equal(out.yaxis.tickformat, ".3~g");
  assert.equal(out.yaxis.exponentformat, "power");
  assert.equal(out.yaxis.title.text, "Probability");
  assert.equal(out.xaxis, undefined); // x runs to 2: left to the theme
  // A chart's own format, a log axis or ordinary values are left alone; a second axis is found by its trace.
  assert.equal(smallValueAxes({ yaxis: { tickformat: ".0%" } }, data).yaxis.tickformat, ".0%");
  assert.equal(smallValueAxes({ yaxis: { type: "log" } }, data).yaxis.tickformat, undefined);
  assert.equal(smallValueAxes({}, [{ x: [1], y: [0.2] }]).yaxis, undefined);
  assert.equal(smallValueAxes({}, [{ x: [1], y: [2e-5], yaxis: "y2" }]).yaxis2.exponentformat, "power");
});

test("every new figure is redrawn from its data, so an axis can't keep Plotly's −1 to 6", async () => {
  // Plotly.react skips a trace whose arrays are the same objects as before,
  // and with a new layout holding no range the axis then kept its default
  // (−1 to 6): the availability chart in reports and share pages. Plot.jsx
  // hands Plotly a new datarevision with each new data or layout.
  const { readFileSync } = await import("node:fs");
  const src = readFileSync(new URL("./components/Plot.jsx", import.meta.url), "utf8");
  assert.match(src, /datarevision: nextRevision\(\)/);
  assert.match(src, /datarevision: nextRevision\(\) \}\), \[merged, rest\.data\]\)/);
  assert.match(src, /layout=\{drawn\}/);
});

test("a chart says what it is: its name, else its axes, then its lines", () => {
  const layout = { xaxis: { title: { text: "t (Hours)" } }, yaxis: { title: { text: "Reliability, R(t)" } } };
  assert.equal(chartName("Pumps — probability plot", layout, [{ name: "Fit" }]), "Pumps — probability plot");
  assert.equal(chartName("", layout, [{ name: "System" }, { name: "Pump" }, { x: [1] }, { name: "edge", showlegend: false }]),
    "Reliability, R(t) against t (Hours): System, Pump");
  assert.match(chartName("", layout, Array.from({ length: 10 }, (_, i) => ({ name: `B${i}` }))), /B7 and 2 more$/);
  assert.equal(chartName(null, undefined, undefined), "Chart");
  // An axis left without a title (dates speak for themselves) still has the theme's title object.
  assert.equal(chartName("", { xaxis: { title: { font: {} } }, yaxis: { title: {} } }, [{ name: "Up" }]), "Chart");
});

test("neighbouring blocks' lines never share a dash", () => {
  for (let i = 0; i < 12; i += 1) assert.notEqual(seriesDash(i), seriesDash(i + 1));
});

test("lines of equal standing: the first solid, and no two of eight share both dash and marker", () => {
  assert.equal(lineDash(0), "solid");
  const looks = Array.from({ length: 8 }, (_, i) => `${lineDash(i)} ${seriesSymbol(i)}`);
  assert.equal(new Set(looks).size, 8);
  assert.equal(new Set(looks.slice(0, 6).map((l) => l.split(" ")[0])).size, 6);
});

test("on a phone a legend drawn inside the plot goes above it, clear of the points", () => {
  const inside = { orientation: "v", x: 0.015, xanchor: "left", y: 0.985, yanchor: "top" };
  assert.equal(themedLayout({ legend: inside }).legend.y, 0.985);
  const phone = themedLayout({ legend: inside }, { narrow: true }).legend;
  assert.deepEqual([phone.orientation, phone.y, phone.yanchor], ["h", 1.02, "bottom"]);
  // One already placed outside stays where its chart put it.
  assert.equal(themedLayout({ legend: { y: -0.2 } }, { narrow: true }).legend.y, -0.2);
});

test("every mark on probability paper carries its percent sign", async () => {
  const { percentTicks } = await import("./plotTheme.js");
  assert.deepEqual(percentTicks(["0.02", "0.5", "1.0", "2%", "50%"]), ["0.02%", "0.5%", "1%", "2%", "50%"]);
  // Labels that aren't in percent, or none, are left as they are.
  assert.deepEqual(percentTicks(["0.1", "0.5"]), ["0.1", "0.5"]);
  assert.equal(percentTicks(undefined), undefined);
});

test("on a phone probability paper leaves out the percentages that run into each other", () => {
  const p = [1, 2, 3, 5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 99];
  const at = p.map((v) => Math.log(-Math.log(1 - v / 100)));
  const layout = { yaxis: { range: [-4.8, 1.7], tickvals: at, ticktext: p.map((v) => `${v}%`) } };
  assert.equal(themedLayout(layout).yaxis.tickvals.length, p.length);
  const phone = themedLayout(layout, { narrow: true }).yaxis;
  assert.deepEqual(phone.ticktext, ["1%", "2%", "5%", "10%", "20%", "30%", "50%", "70%", "90%", "99%"]);
  const gaps = phone.tickvals.slice(1).map((v, i) => v - phone.tickvals[i]);
  assert.ok(gaps.every((g) => g >= 0.07 * 6.5 - 1e-9), "each a line of text from the next");
  // Names down the side are all kept, however many.
  const names = { yaxis: { range: [0, 40], tickvals: p.map((_, i) => i), ticktext: p.map((v) => `Unit ${v}`) } };
  assert.equal(themedLayout(names, { narrow: true }).yaxis.tickvals.length, p.length);
});

test("on a phone a long x-axis title goes on to a second line; elsewhere, and a short one, stay as they are", () => {
  const text = "Time (Days) · simulated A(t), smoothed over ≈ 18 days";
  const layout = { xaxis: { title: { text } }, yaxis: { title: { text: "Availability" } } };
  assert.equal(themedLayout(layout).xaxis.title.text, text);
  const phone = themedLayout(layout, { narrow: true });
  assert.equal(phone.xaxis.title.text, "Time (Days) · simulated A(t), smoothed<br>over ≈ 18 days");
  const beside = { xaxis: { title: { text: "Hazard ratio: the failure rate × (1 = no effect)" } }, yaxis: { type: "category" } };
  assert.equal(themedLayout(beside, { narrow: true }).xaxis.title.text, "Hazard ratio: the failure<br>rate × (1 = no effect)");
  assert.equal(phone.xaxis.title.standoff, 10); // the theme's own title settings stay
  assert.equal(phone.yaxis.title.text, "Availability");
  assert.equal(layout.xaxis.title.text, text); // the caller's layout isn't changed
  assert.equal(themedLayout({ xaxis: { title: { text: "Time (hours)" } } }, { narrow: true }).xaxis.title.text, "Time (hours)");
  assert.equal(wrapTitle("One line<br>and a second line that is long enough to wrap"), "One line<br>and a second line that is long enough to wrap");
});

test("bars that touch have square corners; the rest are rounded", () => {
  assert.equal(themedLayout({ bargap: 0 }).barcornerradius, 0);
  assert.equal(themedLayout({ bargap: 0.35 }).barcornerradius, 3);
  assert.equal(themedLayout({}).barcornerradius, 3);
});
