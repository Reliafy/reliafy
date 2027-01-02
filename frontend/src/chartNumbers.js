// The numbers a chart draws, read back from its Plotly traces: for its table (the "Table" button beside
// PNG and SVG) and for reading it with the arrow keys. Pure: chartNumbers.test.js covers it.
//
// One place reads every chart, so a chart needs nothing of its own. What can't be read honestly is left
// out: an axis drawn as probability paper holds transformed numbers, so its points are read from the
// words they show on hover, or not at all.
//
// A trace whose drawn numbers aren't its own (probability paper; a bar on a date axis, whose length is in
// milliseconds) says them in its `meta.columns`: [{ name, sub, cells, tickformat }], a cell a point.
import { formatDate, formatDateTime } from "./dates.js";
import { formatPercent, formatPlain } from "./format.js";

// The words of a chart's text, without the tags a chart draws. Anything else between < and > is somebody's
// words ("Stress <50 MPa, age >10"): the chart shows them, so they stay.
const TAGS = /<\/?(?:a|b|em|i|s|span|sub|sup|u)(?:\s[^<>]*)?>/gi;
export const plain = (t) => String((typeof t === "string" ? t : t?.text) || "").replace(/<br\s*\/?>/gi, " ").replace(TAGS, "")
  .replace(/&nbsp;/g, " ").replace(/\s+/g, " ").trim();

const axisKey = (trace, dim) => `${dim}axis${String(trace?.[`${dim}axis`] || dim).slice(1)}`;
const axisOf = (layout, trace, dim) => layout?.[axisKey(trace, dim)] || {};

// Marks with words of their own that aren't the numbers they sit at: probability paper.
export function isPaper(axis) {
  if (!Array.isArray(axis?.tickvals) || !Array.isArray(axis?.ticktext) || !axis.tickvals.length) return false;
  return axis.tickvals.some((v, i) => {
    const n = Number(String(axis.ticktext[i] ?? "").replace(/[,%\s]/g, ""));
    return typeof v === "number" && axis.ticktext[i] !== "" && Number.isFinite(n)
      && Math.abs(n - v) > 1e-6 * Math.max(1, Math.abs(v)) && Math.abs(n / 100 - v) > 1e-6 * Math.max(1, Math.abs(v));
  });
}

const DAY = /^\d{4}-\d{2}-\d{2}/;
const isDate = (v) => typeof v === "string" && DAY.test(v);
const AT = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/; // a moment on a date axis, on the axis's own clock
const atMidnight = (v) => AT.exec(v)?.[2] === "00:00";
// A date as a spreadsheet reads it: "2026-02-03 08:00".
const fileDate = (v) => v.replace(/^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}).*$/, "$1 $2");

// A value as its axis writes it: a share as a percentage, a date day first, the rest to four figures.
export function axisText(v, axis) {
  if (v === null || v === undefined || v === "") return "";
  if (typeof v === "string") {
    if (!isDate(v)) return plain(v);
    return (AT.test(v) && !atMidnight(v) ? formatDateTime(`${v.slice(0, 16)}Z`, { utc: true }) : formatDate(DAY.exec(v)[0])) || v;
  }
  if (typeof v !== "number" || !Number.isFinite(v)) return "";
  if (Array.isArray(axis?.tickvals) && Array.isArray(axis?.ticktext)) {
    const at = axis.tickvals.indexOf(v);
    if (at >= 0 && !Number.isFinite(Number(String(axis.ticktext[at]).replace(/[,%\s]/g, "")))) return plain(axis.ticktext[at]);
  }
  return /%$/.test(axis?.tickformat || "") ? formatPercent(v, { sig: 4 }) : formatPlain(v, { sig: 4 });
}

const noLine = (t) => t?.line?.width === 0;
const listed = (t) => Array.isArray(t?.x) && Array.isArray(t?.y) && t.x.length > 0;
const drawn = (v) => v !== null && v !== undefined && v !== "" && !(typeof v === "number" && !Number.isFinite(v));

// A band's two edges: a closed outline (up one way, back the other), or the pair bandPair() draws.
function bandOf(trace, before) {
  if (trace.fill === "toself" && noLine(trace)) {
    const n = trace.x.length;
    if (n % 2 || !trace.x.every((v, i) => v === trace.x[n - 1 - i])) return null;
    const half = n / 2;
    const one = trace.y.slice(0, half);
    const other = trace.y.slice(half).reverse();
    const up = one.reduce((s, v, i) => s + (v - other[i]), 0) >= 0;
    return { x: trace.x.slice(0, half), lower: up ? other : one, upper: up ? one : other };
  }
  if (trace.fill === "tonexty" && noLine(trace) && before && noLine(before) && before.x.length === trace.x.length) {
    return { x: trace.x, lower: before.y, upper: trace.y };
  }
  return null;
}

// Every line, set of points, bars and band the chart shows, in the order drawn:
// { kind: "points" | "band", curve, name, x, y, text, lower, upper }.
export function chartSeries(data, layout = {}) {
  const out = [];
  const traces = data || [];
  traces.forEach((t, curve) => {
    if (!listed(t) || t.visible === false || t.visible === "legendonly") return;
    const next = traces[curve + 1];
    if (noLine(t) && next && next.fill === "tonexty" && noLine(next)) return; // a band's lower edge: read with its upper
    const paper = isPaper(axisOf(layout, t, "x")) || isPaper(axisOf(layout, t, "y"));
    const band = t.fill ? bandOf(t, traces[curve - 1]) : null;
    if (t.fill && noLine(t)) {
      if (band && !paper) out.push({ kind: "band", curve, name: plain(t.name) || "Range", xaxis: axisKey(t, "x"), yaxis: axisKey(t, "y"), ...band });
      return;
    }
    if (t.mode === "text" || (t.mode === "lines" && noLine(t))) return;
    const text = Array.isArray(t.text) ? t.text.map(plain) : null;
    const columns = Array.isArray(t.meta?.columns) && t.meta.columns.length ? t.meta.columns : null;
    if (paper && !text && !columns) return;
    out.push({
      kind: "points", curve, name: plain(t.name), xaxis: axisKey(t, "x"), yaxis: axisKey(t, "y"), paper,
      flat: t.type === "bar" && t.orientation === "h", quiet: t.hoverinfo === "skip" || t.hoverinfo === "none",
      x: t.x, y: t.y, text, columns,
    });
  });
  return out;
}

const axisName = (layout, key) => plain(layout?.[key]?.title);

// The series the arrow keys go along: what a pointer could read, without the bands and guide lines.
export function readable(series) {
  return (series || []).filter((s) => s.kind === "points" && !s.quiet)
    .map((s) => ({ ...s, at: s.x.map((_, i) => i).filter((i) => drawn(s.x[i]) && drawn(s.y[i])) }))
    .filter((s) => s.at.length);
}

// One point in words: "Fit, 1,240: 38%", with the axes' names where the line has none of its own.
export function pointWords(s, i, layout = {}) {
  const lead = s.name ? `${s.name}. ` : "";
  if (s.paper && s.text) return `${lead}${s.text[i]}`;
  if (s.columns) return lead + s.columns.map((c) => `${c.name}: ${axisText(c.cells[i], c)}`).join(". ");
  const x = axisText(s.x[i], layout?.[s.xaxis]);
  const y = axisText(s.y[i], layout?.[s.yaxis]);
  const xName = axisName(layout, s.xaxis);
  const yName = axisName(layout, s.yaxis);
  const part = (name, v) => (name ? `${name}: ${v}` : v);
  return lead + (s.flat ? [part(yName, y), part(xName, x)] : [part(xName, x), part(yName, y)]).join(". ");
}

// Where a key takes the reader from { line, step }: along the line, to the next one, or to an end. Null
// for a key that isn't the chart's. Going to another line keeps the place along it.
export function keyMove(key, at, lines) {
  if (!lines.length) return null;
  const line = Math.min(at?.line ?? 0, lines.length - 1);
  const last = lines[line].at.length - 1;
  const step = Math.min(at?.step ?? -1, last);
  const tenth = Math.max(1, Math.round((last + 1) / 10));
  if (key === "ArrowRight") return { line, step: Math.min(last, step + 1) };
  if (key === "ArrowLeft") return { line, step: Math.max(0, step - 1) };
  if (key === "PageDown") return { line, step: Math.min(last, Math.max(0, step) + tenth) };
  if (key === "PageUp") return { line, step: Math.max(0, step - tenth) };
  if (key === "Home") return { line, step: 0 };
  if (key === "End") return { line, step: last };
  if (key === "ArrowDown" || key === "ArrowUp") {
    if (at?.step === undefined || at.step < 0) return { line, step: 0 };
    const to = (line + (key === "ArrowDown" ? 1 : lines.length - 1)) % lines.length;
    const share = last > 0 ? step / last : 0;
    return { line: to, step: Math.round(share * (lines[to].at.length - 1)) };
  }
  return null;
}

const sameX = (a, b) => a.length === b.length && a.every((v, i) => v === b[i]);

// The chart as tables: series drawn over the same values share one, a column each; a band is two
// columns. [{ name, head: [{ name, sub }], rows: [[…]], raw: [[…]] }], `raw` the numbers as drawn.
export function chartTables(data, layout = {}) {
  const tables = [];
  const columns = (s) => {
    const ax = layout?.[s.yaxis];
    if (s.kind === "band") {
      return [{ name: s.name, sub: "lower", cells: s.lower, ax }, { name: s.name, sub: "upper", cells: s.upper, ax }];
    }
    return [{ name: s.name || axisName(layout, s.yaxis) || "Value", cells: s.y, ax }];
  };
  for (const s of chartSeries(data, layout)) {
    if (s.columns) {
      tables.push({ name: s.name, key: null, cols: s.columns.map((c) => ({ ...c, ax: c })) });
    } else if (s.paper) {
      // A point's words in two halves ("18 hours · 25% failed") are two columns: across, then the point's own.
      const halves = s.text.map((v) => v.split(" · "));
      const cols = halves.every((h) => h.length === 2) && axisName(layout, s.xaxis)
        ? [{ name: axisName(layout, s.xaxis), cells: halves.map((h) => h[0]), words: true }, { name: s.name || "Point", cells: halves.map((h) => h[1]), words: true }]
        : [{ name: s.name || "Point", cells: s.text, words: true }];
      tables.push({ name: s.name, key: null, cols });
    } else if (s.flat) {
      tables.push({ name: s.name, key: null, cols: [
        { name: axisName(layout, s.yaxis) || "Name", cells: s.y, ax: layout?.[s.yaxis] },
        { name: axisName(layout, s.xaxis) || s.name || "Value", cells: s.x, ax: layout?.[s.xaxis] }] });
    } else {
      const same = tables.find((t) => t.key === s.xaxis && sameX(t.x, s.x));
      if (same) same.cols.push(...columns(s));
      else {
        tables.push({ name: s.name, key: s.xaxis, x: s.x,
          cols: [{ name: axisName(layout, s.xaxis) || (s.x.some(isDate) ? "Date" : "Across"), cells: s.x, ax: layout?.[s.xaxis] }, ...columns(s)] });
      }
    }
  }
  return tables.map(({ name, cols }) => {
    const keep = cols[0].cells.map((_, i) => i).filter((i) => cols.some((c, k) => (k > 0 || cols.length === 1) && drawn(c.cells[i])));
    return {
      name, head: cols.map(({ name: n, sub }) => ({ name: n, sub })), words: !!cols[0].words,
      rows: keep.map((i) => cols.map((c) => (c.words ? c.cells[i] : axisText(c.cells[i], c.ax)))),
      raw: keep.map((i) => cols.map((c) => (!drawn(c.cells[i]) ? "" : isDate(c.cells[i]) ? fileDate(c.cells[i]) : c.cells[i]))),
    };
  }).filter((t) => t.rows.length);
}

// Rows to show of a long table: every one up to `most`, else an even pick that keeps both ends.
export function evenRows(rows, most = 60) {
  if (rows.length <= most) return rows;
  const step = (rows.length - 1) / (most - 1);
  return Array.from({ length: most }, (_, i) => rows[Math.round(i * step)]);
}

// The tables one under another, for a CSV: the numbers as drawn, a blank line between two.
export function chartCsvRows(tables) {
  return tables.flatMap((t, i) => [
    ...(i ? [[]] : []), ...(tables.length > 1 && t.name ? [[t.name]] : []),
    t.head.map((h) => [h.name, h.sub].filter(Boolean).join(", ")), ...t.raw]);
}
