// The chart component, bound to Plotly's *basic* build (scatter, bar and pie
// traces on cartesian axes — every chart the app draws). The default
// ``react-plotly.js`` export bundles the complete, unminified plotly.js
// (~11 MB of source, ~1.5 MB gzipped); the basic build is ~0.3 MB gzipped.
// Using another trace type (heatmap, box, histogram, …) needs a larger build.
//
// Every chart wears the shared theme (src/plotTheme.js): its layout and config
// are merged over the theme's, so a call site sets only what is particular to
// its chart. `download="Bearings — probability plot"` adds small PNG and SVG
// buttons that save the chart named after it (the Plotly toolbar is off);
// `csv={{ rows: () => [[…]], filename }}` adds a CSV button beside them that
// saves the numbers drawn (csv.js downloadCsv). `caption` (lines of text) goes
// under the title of the saved picture only: the figures the page shows beside it.
//
// Zoom: every chart can be zoomed (drag a box) and panned. While any
// axis is off the range it was drawn with, a "Reset zoom" button shows in the
// plot area's top right corner; it, a double-click on the chart, or Escape
// with the button focused, puts the axes back.
//
// Touch: a finger that starts on a chart scrolls the page, as anywhere else on
// it: Plotly isn't given the touch, so no zoom box is drawn under a swipe. A tap
// still reads a point (the browser passes it on as a mouse's move and click). A
// chart made to be dragged on says so with a `dragmode` in its layout, and keeps
// the finger.
//
// Keyboard: a chart is one stop for Tab. Left and right go along a line and show
// each point's label as the pointer would, up and down change line, Home and End
// go to its ends, Escape puts the label away. "Table", beside PNG and SVG, lists
// the numbers drawn (chartNumbers.js reads both out of the traces).
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import createPlotlyComponent from "react-plotly.js/factory";
import Plotly from "plotly.js-basic-dist-min";
import { chartSeries, chartTables, keyMove, pointWords, readable } from "../chartNumbers.js";
import { downloadCsv } from "../csv.js";
import { saveUrl } from "../download.js";
import ChartTable from "./ChartTable.jsx";
import {
  DATE_LOCALE, DOWNLOAD_ROW, INK, SURFACE, axisRanges, chartFileName, chartName, downloadCorner, lineReachesCorner, minPlotSize, ownHeight,
  reachesCorner, resetZoomUpdate, shorterBy, smallValueAxes, strokeBox, themedConfig, themedLayout, zoomedAxes,
} from "../plotTheme.js";

const PlotlyPlot = createPlotlyComponent(Plotly);

// Distinct for every figure drawn (see `drawn` below): only its change matters.
let revisions = 0;
const nextRevision = () => (revisions += 1);

const NARROW = "(max-width: 720px)";
// Where the download buttons always have a row of their own (index.css, .plot-dl).
const ROW_ALWAYS = "(max-width: 720px), (hover: none)";
// Clear space kept between what's under that corner and the buttons.
const CORNER_GAP = 6;
// What the buttons mustn't cover: a chart's words, and its bars, points and error bars. Its lines are read
// along their length (lineReachesCorner): a line's box is mostly empty.
const WORDS = ".legend .legendtext, .legend .legendtitletext, .annotation-text, .textpoint text";
const MARKS = ".barlayer .point path, .scatterlayer .points path, .errorbar path";
const LINES = ".scatterlayer path.js-line";

const keepFromPlotly = (e) => e.stopPropagation();

// Whether a line drawn as an SVG path runs under `corner` (one with no width, a band's edge, isn't seen).
function pathReaches(path, corner) {
  if (!reachesCorner(corner, [strokeBox(path.getBoundingClientRect())]) || !(parseFloat(getComputedStyle(path).strokeWidth) > 0)) return false;
  const length = path.getTotalLength();
  const screen = path.getScreenCTM();
  return !!screen && lineReachesCorner(corner, length, (at) => path.getPointAtLength(at).matrixTransform(screen));
}

const media = (query) => (typeof window !== "undefined" && window.matchMedia ? window.matchMedia(query) : null);

function useMedia(query) {
  const [matches, setMatches] = useState(() => !!media(query)?.matches);
  useEffect(() => {
    const mq = media(query);
    if (!mq) return undefined;
    const on = () => setMatches(mq.matches);
    on();
    mq.addEventListener?.("change", on);
    return () => mq.removeEventListener?.("change", on);
  }, [query]);
  return matches;
}

// Save the chart as a PNG (2x, for slides) or an SVG (for print and editing):
// on white, at a readable width, titled with its name. `height`: the chart's
// height on screen plus any row it gave up to the buttons, so the image is the
// same wherever the buttons sit.
async function downloadImage(gd, title, format, height = 0, caption = []) {
  if (!gd) return;
  height = height || gd.offsetHeight || gd.layout?.height || 400;
  const extra = 18 * caption.length; // a line of its own for each line of the caption, under the title
  const layout = {
    ...gd.layout,
    paper_bgcolor: SURFACE,
    plot_bgcolor: SURFACE,
    title: {
      text: [title, ...caption.map((line) => `<span style="font-size:12px">${line}</span>`)].join("<br>"), x: 0, xref: "paper", xanchor: "left", y: 1, yref: "container", yanchor: "top",
      pad: { t: 16 }, font: { size: 15, color: INK },
    },
    // Room for the title above the legend, which the theme puts above the plot.
    margin: { ...(gd.layout?.margin || {}), t: Math.max(gd.layout?.margin?.t || 0, 80) + extra },
    width: 1000,
    height: height + 48 + extra,
  };
  const size = { width: 1000, height: height + 48 + extra, scale: format === "png" ? 2 : 1 };
  const url = await Plotly.toImage({ data: gd.data, layout, config: DATE_LOCALE }, { format, ...size });
  saveUrl(url, chartFileName(title, format), { append: true });
}

export function DownloadIcon() {
  return (
    <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor"
         strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
      <path d="M8 2.5v8M4.5 7 8 10.5 11.5 7M3 13.5h10" />
    </svg>
  );
}

// ``fill``: the chart takes its container's height instead of a fixed one
// (the model pages, whose tabs fit the screen). The caller gives the
// container its size (components/model/ModelFrame.css: .plot-fill); the
// chart follows it as it changes, not only when the window does.
export default function Plot({
  layout,
  config,
  download = null,
  caption = undefined,
  csv = null,
  style,
  useResizeHandler = true,
  onInitialized,
  onUpdate,
  onAfterPlot,
  onDoubleClick,
  fill = false,
  label = "",
  className,
  ...rest
}) {
  const narrow = useMedia(NARROW);
  const rowAlways = useMedia(ROW_ALWAYS);
  const gd = useRef(null);
  const frame = useRef(null);
  const box = useRef(null);
  // The download buttons show over the chart's top right corner on hover and
  // need no room of their own, unless something drawn reaches that corner (legend
  // text, the tallest bar, a line's end): then they take a slim row above the
  // chart, cut from the chart's own height.
  const [reached, setReached] = useState(false);
  const ownRow = !!download && reached && !rowAlways;

  const merged = useMemo(() => {
    // A filling chart has no height of its own; one that has gives the
    // buttons' row its height, so the chart is no taller with the row.
    const own = fill ? (layout ? { ...layout, height: undefined } : layout) : ownRow ? shorterBy(layout, DOWNLOAD_ROW) : layout;
    return themedLayout(smallValueAxes(own, rest.data), { narrow });
  }, [layout, narrow, fill, ownRow, rest.data]);
  // Each new figure is redrawn from its data, not just restyled: Plotly.react
  // skips a trace whose arrays are the same objects as last time, and a new
  // layout with no range then keeps the axis's default range (−1 to 6) in
  // place of the autorange (the availability chart in reports and share
  // pages, whose curve arrays outlive a re-render). A new `datarevision`
  // with each new data or layout makes it recompute, autorange included.
  const drawn = useMemo(() => ({ ...merged, datarevision: nextRevision() }), [merged, rest.data]);
  // Double-click resets through resetZoom below, not Plotly's own, so it puts
  // the axes back exactly as the button does (Plotly's autoranged a 0–1 axis).
  const cfg = useMemo(() => themedConfig({ doubleClick: false, ...config }), [config]);
  // The ranges the chart is drawn with, taken before Plotly writes the user's
  // zoom into the layout it is handed.
  const initial = useMemo(() => axisRanges(merged), [merged]);
  const measure = useCallback(() => {
    const el = gd.current;
    const dl = frame.current?.querySelector(":scope > .plot-dl");
    if (!el || !dl) return;
    const chart = el.getBoundingClientRect();
    if (!chart.width || !chart.height) return; // not on screen (a closed tab): keep the last answer
    // Zoomed in, anything can reach the corner; moving the buttons then would redraw the chart and lose the zoom.
    if (zoomedAxes(el.layout, initial).length) return;
    const corner = downloadCorner(chart, dl.offsetWidth + CORNER_GAP);
    const boxes = (which) => Array.from(el.querySelectorAll(which), (t) => t.getBoundingClientRect());
    setReached(reachesCorner(corner, [...boxes(WORDS), ...boxes(MARKS).map(strokeBox)])
      || Array.from(el.querySelectorAll(LINES)).some((path) => pathReaches(path, corner)));
  }, [initial]);
  // Text is measured again once the page's font has loaded: it sets the widths.
  useEffect(() => {
    if (!download || typeof document === "undefined" || !document.fonts?.ready) return undefined;
    let live = true;
    document.fonts.ready.then(() => { if (live) measure(); }).catch(() => {});
    return () => { live = false; };
  }, [download, measure]);
  // The zoomed axes, and where the reset button sits: the plot area's top right
  // corner, measured from the graph div within its positioned container.
  const [zoom, setZoom] = useState(null);
  const checkZoom = useCallback((div) => {
    const el = div || gd.current;
    if (!el) return;
    const axes = zoomedAxes(el.layout, initial);
    if (!axes.length) { setZoom((z) => (z ? null : z)); return; }
    const size = el._fullLayout?._size || { l: 0, t: 0, w: el.offsetWidth };
    const top = el.offsetTop + size.t + 4;
    const right = Math.max(0, el.offsetWidth - size.l - size.w) + 4;
    setZoom((z) => (z && z.top === top && z.right === right && z.axes.join() === axes.join() ? z : { axes, top, right }));
  }, [initial]);
  const resetZoom = useCallback(() => {
    const el = gd.current;
    const axes = el ? zoomedAxes(el.layout, initial) : [];
    if (!axes.length) return;
    Plotly.relayout(el, resetZoomUpdate(axes, initial))?.catch?.(() => {});
  }, [initial]);
  // Never drawn in a box narrower (or, filling, shorter) than its margins plus a
  // plot area: a squeezed box gave Plotly a 2 px plot and axis titles at -Infinity.
  const least = useMemo(() => minPlotSize(merged), [merged]);

  // A filling chart redraws at its box's size when the box changes (a panel
  // beside it loading, the header wrapping, the buttons' row coming or
  // going), which no window event reports.
  useEffect(() => {
    if (!fill || typeof ResizeObserver === "undefined" || !box.current) return undefined;
    let raf = 0;
    const ro = new ResizeObserver(() => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        if (gd.current && gd.current.isConnected) Plotly.Plots.resize(gd.current).catch?.(() => {});
      });
    });
    ro.observe(box.current);
    return () => { cancelAnimationFrame(raf); ro.disconnect(); };
  }, [fill]);

  // Plotly's graph is a stack of unnamed drawings: one image with a name, for a screen reader. One whose
  // points can be read takes the arrow keys itself ("application": a screen reader hands them over).
  const said = useMemo(() => chartName(label || download, merged, rest.data), [label, download, merged, rest.data]);
  const lines = useMemo(() => readable(chartSeries(rest.data, merged)), [rest.data, merged]);
  const helpId = useId();
  const name = useCallback((div) => {
    div.setAttribute("aria-label", said);
    div.setAttribute("role", lines.length ? "application" : "img");
    for (const [k, v] of [["tabindex", "0"], ["aria-roledescription", "chart"], ["aria-describedby", helpId]]) {
      if (lines.length) div.setAttribute(k, v);
      else div.removeAttribute(k);
    }
  }, [said, lines, helpId]);
  useEffect(() => { if (gd.current) name(gd.current); }, [name]);

  // Where the arrow keys are ({ line, step }), what's read out there, and whether the keys' help shows.
  const place = useRef(null);
  const [spoken, setSpoken] = useState("");
  const [keysShown, setKeysShown] = useState(false);
  useEffect(() => { place.current = null; }, [lines]);
  const leavePoint = () => {
    if (!place.current) return false;
    place.current = null;
    setSpoken("");
    if (gd.current) Plotly.Fx.unhover(gd.current);
    return true;
  };
  const onKeyDown = (e) => {
    const el = gd.current;
    if (!el || e.target !== el || !lines.length || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    if (e.key === "Escape") { if (leavePoint()) e.preventDefault(); return; }
    const to = keyMove(e.key, place.current, lines);
    if (!to) return;
    e.preventDefault();
    place.current = to;
    const s = lines[to.line];
    const i = s.at[to.step];
    const axis = (key) => key[0] + key.slice(5);
    Plotly.Fx.hover(el, [{ curveNumber: s.curve, pointNumber: i }], axis(s.xaxis) + axis(s.yaxis));
    setSpoken(pointWords(s, i, merged));
  };
  const keyed = lines.length ? {
    onKeyDown,
    onFocus: (e) => { if (e.target === gd.current) setKeysShown(e.target.matches(":focus-visible")); },
    onBlur: (e) => { if (e.target === gd.current) { setKeysShown(false); leavePoint(); } },
  } : {};
  const help = lines.length > 0 && (
    <>
      <span id={helpId} className={keysShown ? "plot-keys text-muted" : "sr-only"}>
        {lines.length > 1 ? "← → along a line, ↑ ↓ to another" : "← → read the points"}
      </span>
      <span className="sr-only" aria-live="polite">{spoken}</span>
    </>
  );
  // The chart's numbers as tables, worked out when they're asked for.
  const [tables, setTables] = useState(null);
  const showTable = lines.length ? () => setTables(chartTables(rest.data, merged)) : null;
  const table = tables && <ChartTable title={download || label || said} tables={tables} onClose={() => setTables(null)} />;

  const plot = (
    <PlotlyPlot
      {...rest}
      layout={drawn}
      config={cfg}
      // A chart with a height of its own holds it on its box too: Plotly drops
      // the layout's height when the window resizes and reads the box's.
      style={fill
        ? { width: "100%", height: "100%", minWidth: least.width, minHeight: least.height, ...style }
        : { width: "100%", height: ownHeight(layout, ownRow ? DOWNLOAD_ROW : 0), minWidth: least.width, ...style }}
      useResizeHandler={useResizeHandler}
      onInitialized={(fig, div) => { gd.current = div; name(div); measure(); checkZoom(div); onInitialized?.(fig, div); }}
      // Also fired on every zoom, pan and double-click (react-plotly's update events).
      onUpdate={(fig, div) => { gd.current = div; measure(); checkZoom(div); onUpdate?.(fig, div); }}
      onAfterPlot={(...args) => { measure(); checkZoom(); onAfterPlot?.(...args); }}
      onDoubleClick={(...args) => { if (cfg.doubleClick === false) resetZoom(); onDoubleClick?.(...args); }}
    />
  );
  const reset = zoom && (
    <button
      type="button"
      className="plot-reset"
      style={{ top: zoom.top, right: zoom.right }}
      title="Reset zoom (or double-click the chart)"
      onClick={resetZoom}
    >
      <ResetIcon />
      Reset zoom
    </button>
  );
  const own = ownRow ? " plot-dl-own" : "";
  const scrolls = layout?.dragmode ? undefined : keepFromPlotly;
  // The saved image is as tall as the chart was before it gave up that row.
  const height = () => (gd.current?.offsetHeight || 0) + (ownRow ? DOWNLOAD_ROW : 0);
  if (fill) {
    return (
      <div className={"plot-fill plot-frame" + own + (className ? " " + className : "")} ref={frame} onTouchStartCapture={scrolls} {...keyed}>
        {download && <DownloadButtons title={download} caption={caption} gd={gd} height={height} csv={csv} onTable={showTable} />}
        <div className="plot-fill-inner" ref={box}>{plot}{reset}</div>
        {help}
        {table}
      </div>
    );
  }
  // Always framed, even without downloads, so the reset button can show over
  // the chart without remounting it (a remount would drop the zoom).
  return (
    <div className={"plot-frame" + own} ref={frame} onTouchStartCapture={scrolls} {...keyed}>
      {download && <DownloadButtons title={download} caption={caption} gd={gd} height={height} csv={csv} onTable={showTable} />}
      {plot}
      {reset}
      {help}
      {table}
    </div>
  );
}

function ResetIcon() {
  return (
    <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" fill="none" stroke="currentColor"
         strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
      <path d="M2.5 8a5.5 5.5 0 1 0 1.6-3.9M2.5 2.5v3h3" />
    </svg>
  );
}

function DownloadButtons({ title, caption, gd, height, csv = null, onTable = null }) {
  return (
    <div className="plot-dl" role="group" aria-label={`Download ${title}`}>
      <DownloadIcon />
      {onTable && (
        <button type="button" className="plot-dl-btn" title="The numbers drawn, as a table"
                aria-label={`Show ${title} as a table`} onClick={onTable}>
          Table
        </button>
      )}
      {["png", "svg"].map((format) => (
        <button
          key={format}
          type="button"
          className="plot-dl-btn"
          title={`Download ${format.toUpperCase()}`}
          aria-label={`Download ${title} as ${format.toUpperCase()}`}
          onClick={() => downloadImage(gd.current, title, format, height?.(), caption)}
        >
          {format.toUpperCase()}
        </button>
      ))}
      {csv && (
        <button type="button" className="plot-dl-btn" title="Download CSV: the numbers drawn"
                aria-label={`Download ${title} as CSV`} onClick={() => downloadCsv(csv.rows(), csv.filename)}>
          CSV
        </button>
      )}
    </div>
  );
}
