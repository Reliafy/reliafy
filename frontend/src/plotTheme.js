// One chart theme for every Plotly chart (#308). `Plot.jsx` deep-merges
// BASE_LAYOUT under each chart's layout and PLOT_CONFIG under its config, so a
// chart sets only what is particular to it (axis titles, ranges, shapes) and
// can still override any of these.
//
// Series carry a role rather than a colour of their own: the fitted curve is
// the accent, observed data is ink, a confidence band is a faint accent fill,
// a reference line is a dashed grey and an optimum is an ink marker with a
// label. Several comparable series (covariate combinations, stress levels,
// items) take COLORWAY in order.

import { csvFileName } from "./csv.js";
import { formatPercent, formatPlain, formatWithUnit, roundSig } from "./format.js";

export const ACCENT = "#235edf"; // accent (blue-600)
export const INK = "#1b1915"; // text (neutral-950)
export const MUTED = "#5f5e57"; // text-secondary (neutral-700)
export const SUBTLE = "#6c6a64"; // text-tertiary, cat-grey (neutral-600)
export const REFERENCE = "#8f8e87"; // chart-reference (neutral-500): dashed reference lines
export const GRID = "#f2f1ed"; // chart-grid (neutral-100)
export const AXIS = "#cdcbc5";
export const DANGER = "#c02523";
export const SUCCESS = "#147f3c";
export const WARNING = "#955b00";
export const SURFACE = "#ffffff"; // card and page surface; marker outlines

// Kinds, not series: model kinds, distribution families, planned work. The
// same palette as the --cat-* roles in tokens.css (blue is the accent).
export const CATEGORY = { blue: ACCENT, pink: "#a7416b", teal: "#00788a", violet: "#7833e7", grey: SUBTLE };

export const DATA_INK = "rgba(27, 25, 21, 0.7)"; // observed data: ink at 70%
export const BAND_FILL = "rgba(35, 94, 223, 0.12)"; // accent at 0.12
export const NEUTRAL_BAND_FILL = "rgba(27, 25, 21, 0.08)"; // a band around observed (ink) data

// Categorical order, led by the accent; validated for colour-vision
// deficiency on adjacent pairs. Assign in order, never by rank.
export const COLORWAY = [ACCENT, "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#4a3aa7", "#e34948"];

// A token's value as the page has it now (tokens.css), for what CSS can't reach:
// Plotly's and cytoscape's colours. `fallback` outside a browser (node tests) or
// before the stylesheet loads.
export function token(name, fallback = "") {
  if (typeof document === "undefined" || typeof getComputedStyle !== "function") return fallback;
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return v || fallback;
}

// A colour at an opacity: "#ffffff", 0.85 → "rgba(255, 255, 255, 0.85)"; an rgb()/rgba()
// keeps its channels with the new alpha. Anything else is returned as it is.
export function withAlpha(colour, alpha) {
  const c = String(colour || "").trim();
  let m = c.match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/i);
  if (m) {
    const h = m[1].length === 3 ? m[1].replace(/./g, (x) => x + x) : m[1];
    const n = parseInt(h, 16);
    return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
  }
  m = c.match(/^rgba?\(\s*([\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)/i);
  return m ? `rgba(${m[1]}, ${m[2]}, ${m[3]}, ${alpha})` : c;
}

// A legend's ground: the surface (bg-surface) at 85%, so what's behind it still shows.
export function legendBg(alpha = 0.85) {
  return withAlpha(token("--bg-surface", SURFACE), alpha);
}

const FONT = '"IBM Plex Sans", system-ui, -apple-system, "Segoe UI", Roboto, sans-serif';

// Date axes read day first: Plotly's own tick and hover text is "Nov 1, 2026".
// The rest of the locale (numbers, month names) is Plotly's English.
export const DATE_LOCALE = {
  locale: "en-GB",
  locales: { "en-GB": { format: { dayMonth: "%-d %b", dayMonthYear: "%-d %b %Y" } } },
};

export const PLOT_CONFIG = {
  displayModeBar: false,
  displaylogo: false,
  responsive: true,
  ...DATE_LOCALE,
};

// Shared by every x/y axis (xaxis, yaxis, xaxis2, …).
const AXIS_BASE = {
  automargin: true,
  zeroline: false,
  linecolor: AXIS,
  tickcolor: AXIS,
  // "12,000", not "12k".
  exponentformat: "none",
  separatethousands: true,
  title: { standoff: 10, font: { color: MUTED, size: 12 } },
};

export const BASE_LAYOUT = {
  autosize: true,
  font: { family: FONT, size: 12, color: MUTED },
  paper_bgcolor: "rgba(0,0,0,0)",
  plot_bgcolor: "rgba(0,0,0,0)",
  colorway: COLORWAY,
  barcornerradius: 3,
  margin: { l: 56, r: 16, t: 16, b: 48 },
  xaxis: { ...AXIS_BASE, showgrid: false, ticks: "outside", ticklen: 4 },
  yaxis: { ...AXIS_BASE, showgrid: true, gridcolor: GRID, showline: false },
  // Above the plot, left-aligned: a legend outside the plot area pushes the
  // margin, so it never sits on the x-axis title.
  legend: {
    orientation: "h",
    x: 0,
    xanchor: "left",
    y: 1.02,
    yanchor: "bottom",
    bgcolor: "rgba(0,0,0,0)",
    font: { color: INK, size: 12 },
  },
  hoverlabel: {
    bgcolor: INK,
    bordercolor: INK,
    font: { family: FONT, color: SURFACE, size: 12 },
  },
};


const isObject = (v) => v !== null && typeof v === "object" && !Array.isArray(v);

// Merge `over` onto `base`, recursing into plain objects; arrays and scalars
// in `over` replace. Neither argument is modified.
export function deepMerge(base, over) {
  if (!isObject(base) || !isObject(over)) return over === undefined ? base : over;
  const out = { ...base };
  for (const [k, v] of Object.entries(over)) {
    out[k] = v === undefined ? base[k] : isObject(v) && isObject(base[k]) ? deepMerge(base[k], v) : v;
  }
  return out;
}

const AXIS_KEY = /^[xy]axis\d*$/;
const NAME_GAP = 8; // px between a list of names up the side and the plot: a marker at 0 reaches 5 or 6 of them

// The chart's layout over the theme. Extra axes (xaxis2, yaxis2) get the same
// axis defaults as the first pair. `narrow` (a phone): level tick labels, and
// fewer of them on x.
const insidePlot = (l) => !!l && l.y >= 0 && l.y <= 1 && l.x >= 0 && l.x <= 1;

// A phone's plot is about 40 characters wide: a longer x-axis title ran out of the picture at both ends,
// so it goes on to more lines there. One with lines of its own is left as it is.
const TITLE_CHARS = 40;
// Names down the side (a category axis) take about a third of that width.
const TITLE_CHARS_BESIDE_NAMES = 26;
export function wrapTitle(text, most = TITLE_CHARS) {
  if (typeof text !== "string" || text.length <= most || text.includes("<")) return text;
  const lines = [""];
  for (const word of text.split(" ")) {
    const line = lines[lines.length - 1];
    if (line && line.length + 1 + word.length > most) lines.push(word);
    else lines[lines.length - 1] = line ? `${line} ${word}` : word;
  }
  return lines.join("<br>");
}

// An axis of fixed percentages with the labels that would run into the one before left out. A line of labels
// is about a fourteenth of a phone's plot. The top one is kept in place of its neighbour, so the axis still
// says where it ends. Other fixed ticks (names, Up and Down) are left alone.
const LABEL_GAP = 0.07;
function spacedPercents(ax) {
  const { tickvals: at, ticktext: words } = ax || {};
  if (!Array.isArray(at) || at.length < 3 || !Array.isArray(words) || !words.every((w) => String(w).endsWith("%"))) return ax;
  const [from, to] = Array.isArray(ax.range) ? ax.range : [at[0], at[at.length - 1]];
  const gap = Math.abs(to - from) * LABEL_GAP;
  const kept = [0];
  for (let i = 1; i < at.length; i++) if (Math.abs(at[i] - at[kept[kept.length - 1]]) >= gap) kept.push(i);
  const last = at.length - 1;
  if (kept[kept.length - 1] !== last && kept.length > 1) kept[kept.length - 1] = last;
  return { ...ax, tickvals: kept.map((i) => at[i]), ticktext: kept.map((i) => words[i]) };
}

export function themedLayout(layout = {}, { narrow = false } = {}) {
  let base = BASE_LAYOUT;
  for (const k of Object.keys(layout)) {
    if (AXIS_KEY.test(k) && !(k in base)) {
      base = { ...base, [k]: k.startsWith("x") ? BASE_LAYOUT.xaxis : BASE_LAYOUT.yaxis };
    }
  }
  if (narrow) {
    base = { ...base };
    for (const k of Object.keys(base)) {
      if (!AXIS_KEY.test(k)) continue;
      // A category axis shows every category; nticks only thins numbers and dates.
      const over = layout[k] || {};
      base[k] = { ...base[k], tickangle: 0, ...(k.startsWith("x") && over.type !== "category" ? { nticks: 4 } : {}) };
    }
  }
  // Bars that touch have square corners: Plotly loses a rounded one that comes to half a pixel high
  // (a share of 0.3%, say), with an error in the console.
  if (layout.bargap === 0) base = { ...base, barcornerradius: 0 };
  // Names down the side stand clear of the first mark: a dot at 0 is centred on the axis, over the end of its name.
  if (layout.yaxis?.type === "category") base = { ...base, yaxis: { ...base.yaxis, ticklabelstandoff: NAME_GAP } };
  const merged = deepMerge(base, layout);
  // On a phone a legend inside the plot covers the points beside it: it goes above, as every other one.
  if (narrow && insidePlot(layout.legend)) merged.legend = BASE_LAYOUT.legend;
  if (narrow) {
    const most = merged.yaxis?.type === "category" ? TITLE_CHARS_BESIDE_NAMES : TITLE_CHARS;
    for (const k of Object.keys(merged)) {
      const title = AXIS_KEY.test(k) && k.startsWith("x") ? merged[k]?.title : null;
      if (title?.text) merged[k] = { ...merged[k], title: { ...title, text: wrapTitle(title.text, most) } };
    }
    // Probability paper's percentages up the side bunch towards the top: those a line apart or more are kept.
    for (const k of Object.keys(merged)) {
      if (k.startsWith("y") && AXIS_KEY.test(k)) merged[k] = spacedPercents(merged[k]);
    }
    // Fixed ticks (probability paper) ignore nticks: keep every k-th on x.
    for (const k of Object.keys(merged)) {
      const ax = merged[k];
      if (!k.startsWith("x") || !AXIS_KEY.test(k) || !Array.isArray(ax?.tickvals) || ax.tickvals.length <= 5) continue;
      const step = Math.ceil(ax.tickvals.length / 4);
      const keep = (_, i) => i % step === 0;
      merged[k] = {
        ...ax,
        tickvals: ax.tickvals.filter(keep),
        ...(Array.isArray(ax.ticktext) ? { ticktext: ax.ticktext.filter(keep) } : {}),
      };
    }
  }
  return merged;
}

// Tiny numbers on an axis (FSE-J06: a fault tree's 2e-7 to 8e-7). The theme's exponentformat "none"
// writes them out in full, and Plotly then shows float noise ("4.004999999", "2.005e-7"). An axis whose
// values all sit below 0.001 gets three significant figures in powers of ten instead, unless the chart
// set its own tick format, or the axis is a log, date or category one. Pure: `node --test` covers it.
const SMALL = 1e-3;

export function smallValueAxes(layout = {}, data = []) {
  const most = {};
  for (const trace of data || []) {
    for (const dim of ["x", "y"]) {
      const values = trace?.[dim];
      if (!Array.isArray(values)) continue;
      const ref = String(trace[`${dim}axis`] || dim);
      const key = `${dim}axis${ref.slice(1)}`;
      for (const v of values) {
        const n = typeof v === "number" ? Math.abs(v) : NaN;
        if (Number.isFinite(n)) most[key] = Math.max(most[key] ?? 0, n);
      }
    }
  }
  let out = layout;
  for (const [key, top] of Object.entries(most)) {
    if (!(top > 0 && top < SMALL)) continue;
    const ax = (layout || {})[key] || {};
    if (ax.tickformat != null || ax.exponentformat != null || ax.tickvals != null
        || ["log", "date", "category"].includes(ax.type)) continue;
    out = { ...out, [key]: { ...ax, tickformat: ".3~g", exponentformat: "power" } };
  }
  return out;
}

export const themedConfig = (config = {}) => deepMerge(PLOT_CONFIG, config);

// ---- Probability-paper hover --------------------------------------------
// The hover reads in the axes' own units ("1,240 hours · 38% failed"), never
// the paper's transformed coordinates. The points' raw values come from the
// fit's ``empirical`` check (same failures, same order); the curve's from
// ``line.t`` / ``line.F`` when the fit sends them. Without them a trace shows
// no hover rather than numbers no one can read.
export function probabilityHoverText(t, F, unit) {
  if (!Array.isArray(t) || !Array.isArray(F) || t.length !== F.length) return null;
  return t.map((x, i) => `${formatWithUnit(x, unit, { sig: 4 })} · ${formatPercent(F[i], { sig: 3 })} failed`);
}

// ---- Series roles ----------------------------------------------------------
// Each takes the rest of the trace (x, y, name, …) and fills in the role's
// style; anything passed wins.

const role = (style) => (trace = {}) => deepMerge({ type: "scatter", ...style }, trace);

// The fitted / estimated curve: accent, 2 px.
export const fitLine = role({ mode: "lines", line: { color: ACCENT, width: 2 } });

// Observed data points: ink at 70%, with a thin surface ring.
export const dataPoints = role({
  mode: "markers",
  marker: { color: DATA_INK, size: 7, line: { color: SURFACE, width: 1 } },
});

// The dash of the i-th of several lines that are secondary to a solid one (a diagram's blocks): with
// its colour, so a reader who can't tell the colours, or a grey print, still matches line and legend.
const DASHES = ["dot", "dash", "dashdot", "longdash", "longdashdot"];
export const seriesDash = (i) => DASHES[i % DASHES.length];

// Several lines of equal standing (stress levels, groups, items): the first solid, the rest each with a
// dash, and each one's points a shape of their own.
export const lineDash = (i) => (i % (DASHES.length + 1) === 0 ? "solid" : seriesDash((i % (DASHES.length + 1)) - 1));
const SYMBOLS = ["circle", "square", "diamond", "triangle-up", "cross", "x", "triangle-down", "star"];
export const seriesSymbol = (i) => SYMBOLS[i % SYMBOLS.length];

// What a chart is, in words, for a screen reader: its name (else its axes), then its lines.
export function chartName(name, layout = {}, data = []) {
  const words = (t) => (typeof t === "string" ? t : t?.text) || ""; // an axis with no title has only its font
  const title = (ax) => words(ax?.title).replace(/<[^>]+>/g, " ").trim();
  const y = title(layout?.yaxis);
  const x = title(layout?.xaxis);
  const what = name || (y && x ? `${y} against ${x}` : y || x);
  const lines = [...new Set((data || []).filter((t) => t?.name && t.showlegend !== false).map((t) => String(t.name)))];
  const shown = lines.length > 8 ? `${lines.slice(0, 8).join(", ")} and ${lines.length - 8} more` : lines.join(", ");
  return [what || "Chart", lines.length > 1 ? shown : ""].filter(Boolean).join(": ");
}

// A line through observed data (e.g. an empirical step curve).
export const dataLine = role({ mode: "lines", line: { color: DATA_INK, width: 1.5 } });

// Confidence band: accent at 0.10, no edge lines. Pass x/y for a closed
// polygon (fill "toself"), or use bandPair() for a lower/upper pair.
export const band = role({
  mode: "lines",
  fill: "toself",
  fillcolor: BAND_FILL,
  line: { width: 0, color: "rgba(0,0,0,0)" },
  hoverinfo: "skip",
});

// A band as two traces: the lower edge (no legend) then the upper filled down
// to it. Put them before the curve they belong to.
export function bandPair(x, lower, upper, extra = {}) {
  const { name, showlegend, fillcolor, ...rest } = extra;
  return [
    deepMerge({ type: "scatter", mode: "lines", line: { width: 0 }, hoverinfo: "skip", showlegend: false }, { x, y: lower, ...rest }),
    deepMerge(
      { type: "scatter", mode: "lines", line: { width: 0 }, hoverinfo: "skip", fill: "tonexty", fillcolor: fillcolor || BAND_FILL },
      { x, y: upper, name, ...(showlegend === undefined ? { showlegend: !!name } : { showlegend }), ...rest },
    ),
  ];
}

// A reference line drawn as a trace (e.g. run-to-failure cost): dashed grey.
export const referenceLine = role({ mode: "lines", line: { color: REFERENCE, width: 1.5, dash: "dash" }, hoverinfo: "skip" });

// A reference line as a layout shape: { x } for a vertical, { y } for a
// horizontal line across the plot.
export function referenceShape({ x, y, ...rest } = {}) {
  const line = { color: REFERENCE, width: 1, dash: "dash" };
  const shape = x != null
    ? { type: "line", x0: x, x1: x, yref: "paper", y0: 0, y1: 1, line }
    : { type: "line", xref: "paper", x0: 0, x1: 1, y0: y, y1: y, line };
  return deepMerge(shape, rest);
}

// The optimum (or the chosen point): an ink marker with its label beside it.
export const optimumMarker = (trace = {}) =>
  deepMerge(
    {
      type: "scatter",
      mode: "markers+text",
      marker: { color: INK, size: 10, line: { color: SURFACE, width: 2 } },
      text: trace.name ? [trace.name] : undefined,
      textposition: "top center",
      textfont: { color: INK, size: 12 },
      cliponaxis: false,
      showlegend: false,
    },
    trace,
  );

// The marker for the evaluated point on a calculator curve.
export const pointMarker = (color = ACCENT) => ({
  type: "scatter",
  mode: "markers",
  marker: { color, size: 9, line: { color: SURFACE, width: 2 } },
  showlegend: false,
  hoverinfo: "y",
});

// ---- The download buttons' corner -------------------------------------------
// The PNG and SVG buttons show over a chart's top right corner (Plot.jsx).
// Where legend text reaches that corner they take a slim row of their own
// instead, cut from the chart's height so the chart is no taller overall.
export const DOWNLOAD_OVER = 32; // the buttons' height over the chart (.plot-dl-btn)
export const DOWNLOAD_ROW = 24; // their own row's height (.plot-dl-own)
export const PLOTLY_HEIGHT = 450; // Plotly's own, for a chart that sets none

// The corner the buttons cover when they sit over the chart: `chart` is the
// chart's box, `width` the buttons' width with a little clear space.
export function downloadCorner(chart, width) {
  return { left: chart.right - width, right: chart.right, top: chart.top, bottom: chart.top + DOWNLOAD_OVER };
}

// Whether any of `boxes` (legend text, each {left, right, top, bottom}) runs
// into `corner`. Boxes that only touch its edge, and empty ones (text not
// drawn), don't count.
export function reachesCorner(corner, boxes) {
  return boxes.some(
    (b) =>
      b.right > b.left && b.bottom > b.top &&
      b.right > corner.left && b.left < corner.right && b.bottom > corner.top && b.top < corner.bottom,
  );
}

// The box of something drawn with a stroke, a half pixel out each way: a level line's own box has no height,
// and a box with none counts as not drawn (above). One that isn't drawn at all stays empty.
export function strokeBox({ left, right, top, bottom }) {
  if (!(right > left || bottom > top)) return { left, right, top, bottom };
  return { left: left - 0.5, right: right + 0.5, top: top - 0.5, bottom: bottom + 0.5 };
}

// Whether a line runs under `corner`: `at(distance)` is the point {x, y} that far along it, of `length` px in
// all. Read every few pixels, so a line that only starts low and ends high isn't taken for one that fills its box.
const LINE_STEP = 6;
export function lineReachesCorner(corner, length, at) {
  if (!(length > 0)) return false;
  const steps = Math.ceil(length / LINE_STEP);
  for (let i = 0; i <= steps; i++) {
    const { x, y } = at((length * i) / steps);
    if (x > corner.left && x < corner.right && y > corner.top && y < corner.bottom) return true;
  }
  return false;
}

// The height of a chart that has one of its own (not one filling its box),
// `less` px of it given up to the buttons' row.
export function ownHeight(layout, less = 0) {
  const height = Number.isFinite(layout?.height) ? layout.height : PLOTLY_HEIGHT;
  return Math.max(height - less, 0);
}

// The smallest box a chart is drawn in. Squeezed narrower than its margins (a
// pane for a moment while the window goes from desktop to phone width), Plotly
// is left a plot area of a pixel or two and places the axis titles at
// -Infinity ("<text> attribute y: Expected length"). The chart keeps at least
// this much room for its plot area beside its margins, whatever its box is,
// and is redrawn at its box's size once the box is wide enough again.
export const MIN_PLOT_AREA = 64;
const marginOf = (layout, side) => {
  const v = layout?.margin?.[side];
  return Number.isFinite(v) && v > 0 ? v : 0;
};
export function minPlotSize(layout) {
  return {
    width: marginOf(layout, "l") + marginOf(layout, "r") + MIN_PLOT_AREA,
    height: marginOf(layout, "t") + marginOf(layout, "b") + MIN_PLOT_AREA,
  };
}

// That chart's layout, `px` shorter: room for the buttons' row above it.
export function shorterBy(layout = {}, px = DOWNLOAD_ROW) {
  return { ...layout, height: ownHeight(layout, px) };
}

// An axis title from the backend in sentence case: "test length" -> "Test length".
export const sentence = (text) => (text ? String(text).charAt(0).toUpperCase() + String(text).slice(1) : text);

// A downloaded chart's file name, as the CSVs are named (csvFileName): what it's of, then what it is.
// "Bearings — probability plot" -> "Bearings probability plot.png".
export function chartFileName(title, format = "png") {
  const text = String(title || "").trim();
  const at = text.lastIndexOf(" — ");
  return at < 0 ? csvFileName(text || "Chart", "", format) : csvFileName(text.slice(0, at), text.slice(at + 3), format);
}

// Ticks for a log axis over [lo, hi] (values, not logs), labelled in full:
// "0.4, 0.6, 1, 2" rather than Plotly's own "4, 6, 1, 2" between decades,
// which read 0.4 as 4. Up to about nine labels: 1, 1.2, 1.5, 2 … 9 where the
// range is short, thinning to 1–9, 1-2-5, 1-3 and powers of ten as it widens;
// a very short range gets evenly spaced ticks. { tickvals, ticktext }, or null.
const MANTISSAS = [
  [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 7, 8, 9], [1, 1.5, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 5, 6, 7, 8, 9],
  [1, 2, 3, 5, 7], [1, 2, 5], [1, 3], [1],
];
export function logTickText(v) {
  return formatPlain(v, { sig: 3 });
}
export function logTicks(lo, hi, max = 9) {
  if (!(lo > 0 && hi > lo && Number.isFinite(lo) && Number.isFinite(hi))) return null;
  const k0 = Math.floor(Math.log10(lo));
  const k1 = Math.ceil(Math.log10(hi));
  const within = (set) => {
    const out = [];
    for (let k = k0; k <= k1; k++) {
      for (const m of set) {
        const v = roundSig(m * 10 ** k, 12);
        if (v >= lo && v <= hi) out.push(v);
      }
    }
    return out;
  };
  let vals = null;
  for (const set of MANTISSAS) {
    const v = within(set);
    if (v.length <= max) { vals = v; break; }
  }
  if (!vals || vals.length < 3) {
    // A short range (0.95 to 1.08): evenly spaced, at a round step.
    const raw = (hi - lo) / 4;
    const p = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * p).find((s) => s >= raw) || 10 * p;
    const out = [];
    for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push(roundSig(v, 12));
    if (out.length >= (vals?.length || 0)) vals = out;
  }
  return { tickvals: vals, ticktext: vals.map(logTickText) };
}

// ---- Zoom and reset -----------------------------------------------
// Every cartesian chart can be zoomed (drag a box) and panned. Plot.jsx shows
// a "Reset zoom" button while any axis is off the range the chart was drawn
// with. Plotly writes the user's range into the layout it was handed, so the
// ranges drawn are snapshotted from the layout before Plotly sees it. (AXIS_KEY: above.)

// {xaxis: {range: [a, b] | null, autorange}, …} for each axis the layout names.
export function axisRanges(layout) {
  const out = {};
  for (const [key, ax] of Object.entries(layout || {})) {
    if (!AXIS_KEY.test(key) || !ax || typeof ax !== "object") continue;
    out[key] = {
      range: Array.isArray(ax.range) ? [...ax.range] : null,
      autorange: ax.autorange === undefined ? true : ax.autorange,
    };
  }
  return out;
}

const sameRange = (a, b) => Array.isArray(a) && Array.isArray(b) && a.length === b.length && a.every((v, i) => String(v) === String(b[i]));

// The axes of the chart now drawn (`current`, the graph div's layout) that the
// user zoomed or panned away from the ranges snapshotted with axisRanges.
export function zoomedAxes(current, initial) {
  const out = [];
  for (const [key, ax] of Object.entries(current || {})) {
    if (!AXIS_KEY.test(key) || !ax || typeof ax !== "object") continue;
    const start = initial?.[key];
    if (start?.range) {
      if (ax.range && !sameRange(ax.range, start.range)) out.push(key);
    } else if (ax.autorange === false) {
      // Zooming or panning turns autorange off; the chart was drawn with it on.
      out.push(key);
    }
  }
  return out;
}

// The Plotly.relayout update that puts those axes back as they were drawn.
export function resetZoomUpdate(axes, initial) {
  const update = {};
  for (const key of axes) {
    const start = initial?.[key];
    if (start?.range) {
      update[`${key}.range`] = [...start.range];
      update[`${key}.autorange`] = false;
    } else {
      update[`${key}.autorange`] = start?.autorange ?? true;
    }
  }
  return update;
}

// Probability paper's marks as the fitting library labels them: in percent, but with the sign only from 2% up
// ("0.5", "1.0", "2%"). Every one gets it, so 0.5% isn't read as a half.
export function percentTicks(labels) {
  const all = (labels || []).map((l) => String(l).trim());
  if (!all.some((l) => l.endsWith("%"))) return labels;
  return all.map((l) => (/^\d+(\.\d+)?$/.test(l) ? `${Number(l)}%` : l));
}
