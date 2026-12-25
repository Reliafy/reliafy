// Printing a share page (#30) or a report. Charts and block diagrams are drawn for the screen, and
// paper is narrower: left alone, they'd be cut on A4 or Letter.
//
// Just before printing, `html.print-layout` switches the page to the printed column's width (A4's, the
// narrower of the two; see views/PublicPage.css). Each chart is then drawn again as wide as its box is in
// that layout, so it fills the column and its text keeps its size. A diagram is drawn around its own
// blocks, whatever part of it the screen shows; when its text would come out small it gets a landscape
// page of its own, with its heading. Everything is put back after printing.

const LAYOUT_CLASS = "print-layout";
const MM = 96 / 25.4; // CSS px in a millimetre
const PT = 0.75; // points in a CSS px

// What both A4 and Letter have room for on a landscape page, inside the margins, with a little to spare.
const LANDSCAPE = { width: 255 * MM, height: 180 * MM };
// The most of a page's height a diagram takes on an upright page, and what a chart that fills a tall
// window has: what's under it then fits on the same page.
const DIAGRAM_MAX = 760;
const CHART_HEIGHT = 320;
// Text smaller than this (pt) is worth a page of its own to enlarge: 8 is easy to read, and a little
// under it isn't worth a page. Where there's room for any size, a block's name is about 11 pt.
const SMALL_PT = 7;
const LARGEST = 0.75;
// Room round a diagram's blocks for what hangs off them (a badge, a link's curve).
const PAD = 28;

// The scale that fits a drawing `width` px wide into `room` px: never above 1.
export function printZoom(width, room) {
  if (!(width > 0) || !(room > 0) || room >= width) return 1;
  return Math.floor((room / width) * 1000) / 1000;
}

// How a diagram is drawn on paper: { scale, wide }. `size` is its blocks' { width, height } at full size,
// `column` the room on the upright page and `landscape` on one turned on its side (null where a browser
// can't turn one page alone), `textPx` its smallest text at full size. The landscape page is taken only
// when the text would be small without it and is a good deal larger with it.
export function diagramFit(size, column, landscape, textPx) {
  const at = (room) => Math.min(LARGEST, printZoom(size.width + 2 * PAD, room.width), printZoom(size.height + 2 * PAD, room.height));
  const upright = at(column);
  const turned = landscape ? at(landscape) : 0;
  const wide = upright * textPx * PT < SMALL_PT && turned > upright * 1.15;
  return { scale: wide ? turned : upright, wide };
}

// The box round every rectangle, or null for none.
export function boundsOf(rects) {
  if (!rects.length) return null;
  const left = Math.min(...rects.map((r) => r.left));
  const top = Math.min(...rects.map((r) => r.top));
  return { left, top, width: Math.max(...rects.map((r) => r.right)) - left, height: Math.max(...rects.map((r) => r.bottom)) - top };
}

function contentWidth(el) {
  if (!el) return 0;
  const style = getComputedStyle(el);
  return el.clientWidth - parseFloat(style.paddingLeft || 0) - parseFloat(style.paddingRight || 0);
}

// A diagram's blocks and links at full size, in its own coordinates, and its smallest text.
function readDiagram(el) {
  const pane = el.querySelector(".react-flow");
  const view = el.querySelector(".react-flow__viewport");
  if (!pane || !view) return null;
  const { a: zoom, e: x, f: y } = new DOMMatrixReadOnly(getComputedStyle(view).transform);
  const box = pane.getBoundingClientRect();
  const drawn = [...view.querySelectorAll(".react-flow__node, .react-flow__edge-path")].map((n) => n.getBoundingClientRect())
    .map((r) => ({ left: (r.left - box.left - x) / zoom, right: (r.right - box.left - x) / zoom,
      top: (r.top - box.top - y) / zoom, bottom: (r.bottom - box.top - y) / zoom }));
  const size = boundsOf(drawn);
  if (!size || !(zoom > 0)) return null;
  const texts = [...view.querySelectorAll(".react-flow__node *")]
    .filter((n) => [...n.childNodes].some((c) => c.nodeType === 3 && c.data.trim()))
    .map((n) => parseFloat(getComputedStyle(n).fontSize)).filter((px) => px > 0);
  return { size, textPx: texts.length ? Math.min(...texts) : 16 };
}

// Only a browser that draws page numbers in the margin (@page margin boxes) can turn one page alone.
const turnsPages = () => typeof window.CSSMarginRule !== "undefined";

// What's above `el` in its report section, or on the page: its headings, which go with it.
function headsAbove(el, root) {
  const scope = el.closest(".report-section") || root;
  const out = [];
  for (let at = el; at && at !== scope; at = at.parentElement) {
    for (let s = at.previousElementSibling; s; s = s.previousElementSibling) if (s.offsetHeight) out.push(s);
  }
  return out;
}

function fitDiagram(el, d, root, keep) {
  const card = el.closest(".card") || el.parentElement;
  const heads = headsAbove(card, root);
  const rest = heads.reduce((h, n) => h + n.offsetHeight + parseFloat(getComputedStyle(n).marginBottom || 0), 0)
    + card.offsetHeight - el.offsetHeight;
  const column = { width: contentWidth(el.parentElement), height: DIAGRAM_MAX };
  const landscape = turnsPages() ? { width: LANDSCAPE.width, height: LANDSCAPE.height - rest } : null;
  const { scale, wide } = diagramFit(d.size, column, landscape, d.textPx);
  const width = wide ? landscape.width : column.width;
  if (wide) {
    for (const n of [card, ...heads]) {
      n.classList.add("print-wide");
      keep(() => n.classList.remove("print-wide"));
    }
  }
  // The drawing's place is a rule in PublicPage.css that reads --print-view, not the drawing's own style: the
  // canvas may still be fitting itself (a page printed as it opens), and would write over that.
  const set = { width: `${width}px`, height: `${Math.ceil((d.size.height + 2 * PAD) * scale)}px`, "min-height": "0", "max-height": "none",
    "--print-view": `translate(${(width - d.size.width * scale) / 2 - d.size.left * scale}px, ${(PAD - d.size.top) * scale}px) scale(${scale})` };
  for (const [k, v] of Object.entries(set)) el.style.setProperty(k, v);
  keep(() => { for (const k of Object.keys(set)) el.style.removeProperty(k); });
}

function fitChart(el, size, draw, keep) {
  const room = contentWidth(el.parentElement) || size.width;
  const frame = el.closest(".plot-fill");
  const height = frame ? CHART_HEIGHT : size.height;
  const was = [el.style.cssText, frame?.style.height];
  const undraw = draw?.(el, { width: room, height });
  el.style.width = `${undraw ? room : size.width}px`;
  el.style.minWidth = "0";
  el.style.height = `${undraw ? height : size.height}px`;
  // Not drawn again: the drawing keeps its size on the screen, and is scaled down to its box.
  const zoom = undraw ? 1 : Math.min(printZoom(size.width, room), printZoom(size.height, height));
  if (!undraw) el.style.zoom = String(zoom);
  if (frame) frame.style.height = `${undraw ? height : Math.ceil(size.height * zoom)}px`;
  keep(() => {
    el.style.cssText = was[0];
    if (frame) frame.style.height = was[1];
    undraw?.();
  });
}

// Fit what's under `root`; returns what puts it back.
function fit(root, draw) {
  const undo = [];
  // Every drawing is measured as it is on the screen, before the print layout applies.
  const charts = [...root.querySelectorAll(".js-plotly-plot")].filter((el) => el.offsetWidth)
    .map((el) => ({ el, width: el.offsetWidth, height: el.offsetHeight }));
  const diagrams = [...root.querySelectorAll(".public-rbd-canvas")].map((el) => ({ el, d: readDiagram(el) }));
  document.documentElement.classList.add(LAYOUT_CLASS);
  for (const { el, d } of diagrams) if (d) fitDiagram(el, d, root, (f) => undo.push(f));
  for (const { el, width, height } of charts) fitChart(el, { width, height }, draw, (f) => undo.push(f));
  return () => {
    document.documentElement.classList.remove(LAYOUT_CLASS);
    for (const f of undo) f();
  };
}

// Fit the page under `root` (a selector) for printing while the browser prints it. `draw` draws a chart
// at a size (chartRedraw.js); without it charts are scaled down. Returns the cleanup for useEffect.
export function installPrintFit(selector, draw = null) {
  if (typeof window === "undefined") return () => {};
  let unfit = null;
  const before = () => {
    unfit ??= fit(document.querySelector(selector) || document.body, draw);
  };
  const after = () => {
    unfit?.();
    unfit = null;
  };
  // beforeprint/afterprint where supported; the print media query as well,
  // for browsers (and headless PDF renderers) that only switch the media.
  const mq = window.matchMedia ? window.matchMedia("print") : null;
  const onMedia = (e) => (e.matches ? before() : after());
  window.addEventListener("beforeprint", before);
  window.addEventListener("afterprint", after);
  mq?.addEventListener?.("change", onMedia);
  return () => {
    window.removeEventListener("beforeprint", before);
    window.removeEventListener("afterprint", after);
    mq?.removeEventListener?.("change", onMedia);
    after();
  };
}
