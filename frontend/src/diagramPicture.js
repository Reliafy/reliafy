// A block diagram as a picture to hand over: the canvas as it's drawn, every block whether in view or
// not, on white under the diagram's name. The shapes and words are read off the page (readCanvas), so
// the picture can't say something the canvas doesn't, and written as plain SVG (diagramSvg), which
// savePicture turns into a PNG. diagramSvg is tested in diagramPicture.test.js, the reading in the
// browser suite.
import { unitInText } from "./components/unitText.js";
import { INK, MUTED, REFERENCE, SURFACE } from "./plotTheme.js";

const FONT = "Arial, Helvetica, sans-serif";
const MARGIN = 24;
const HEAD = 56;
const ARROW = 7;

const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const n1 = (v) => String(Math.round(v * 10) / 10);

// The quiet line under the diagram's name: what kind it is and the unit its times are in.
export function pictureWords({ network = false, repairable = false, safety = false, unit = "" } = {}) {
  const kind = network ? "Network" : safety ? "Safety function" : `Reliability block diagram, ${repairable ? "repairable" : "not repaired"}`;
  return unit ? `${kind} · times in ${unitInText(unit)}` : kind;
}

// Shapes: { kind: "path", d, stroke, width, arrow } | { kind: "box", x, y, w, h, r, fill, stroke, line, dash }
//         | { kind: "text", x, y, w, text, size, weight, fill } | { kind: "svg", x, y, w, h, html, color }
function shapeSvg(s) {
  if (s.kind === "path") {
    return `<path d="${esc(s.d)}" fill="none" stroke="${s.stroke}" stroke-width="${n1(s.width)}"${s.arrow ? ' marker-end="url(#to)"' : ""}/>`;
  }
  if (s.kind === "box") {
    return `<rect x="${n1(s.x)}" y="${n1(s.y)}" width="${n1(s.w)}" height="${n1(s.h)}" rx="${n1(s.r || 0)}" fill="${s.fill || "none"}"`
      + `${s.line ? ` stroke="${s.stroke}" stroke-width="${n1(s.line)}"${s.dash ? ' stroke-dasharray="4 3"' : ""}` : ""}/>`;
  }
  if (s.kind === "svg") {
    return `<svg x="${n1(s.x)}" y="${n1(s.y)}" width="${n1(s.w)}" height="${n1(s.h)}" viewBox="${esc(s.viewBox)}" color="${s.color}"${s.attrs || ""}>${s.html}</svg>`;
  }
  // The page's own font isn't in the file: the width it took holds the words inside their block.
  return `<text x="${n1(s.x)}" y="${n1(s.y)}" font-size="${n1(s.size)}" font-weight="${s.weight || 400}" fill="${s.fill}"`
    + `${s.w > 0 && s.text.length > 1 ? ` textLength="${n1(s.w)}" lengthAdjust="spacingAndGlyphs"` : ""}${s.middle ? ' text-anchor="middle"' : ""}>${esc(s.text)}</text>`;
}

// { svg, width, height } of the shapes under a title and one quieter line; null when nothing is drawn.
export function diagramSvg(shapes, box, { title, sub = "" }) {
  if (!shapes.length || !box) return null;
  const width = Math.ceil(Math.max(box.w + 2 * MARGIN, 9 * String(title).length + 2 * MARGIN, 320));
  const height = Math.ceil(box.h + HEAD + 2 * MARGIN);
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" font-family="${FONT}">`
    + `<defs><marker id="to" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="${ARROW}" markerHeight="${ARROW}" markerUnits="userSpaceOnUse" orient="auto">`
    + `<path d="M0 0 L10 5 L0 10 Z" fill="${REFERENCE}"/></marker></defs>`
    + `<rect width="100%" height="100%" fill="${SURFACE}"/>`
    + `<text x="${MARGIN}" y="${MARGIN + 14}" font-size="16" font-weight="600" fill="${INK}">${esc(title)}</text>`
    + (sub ? `<text x="${MARGIN}" y="${MARGIN + 34}" font-size="12" fill="${MUTED}">${esc(sub)}</text>` : "")
    + `<g transform="translate(${n1(MARGIN - box.x)} ${n1(MARGIN + HEAD - box.y)})">${shapes.map(shapeSvg).join("")}</g></svg>`;
  return { svg, width, height };
}

const seen = (color) => color && color !== "transparent" && !/^rgba\(.*,\s*0\)$/.test(color);

// A block's outline is quieter on the page than print shows: one too faint on white takes the
// picture's own line colour. A coloured outline (working, failed) is kept.
function outline(color) {
  const [r, g, b] = (color.match(/[\d.]+/g) || []).map(Number);
  const lin = (v) => ((v / 255 + 0.055) / 1.055) ** 2.4;
  return Number.isFinite(b) && 1.05 / (0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b) + 0.05) < 3 ? REFERENCE : color;
}

// The words of one text node as the lines they take on the page, cut where their box cuts them.
function linesOf(node, clip) {
  const range = document.createRange();
  const lines = [];
  let cut = false;
  for (let i = 0; i < node.data.length && !cut; i += 1) {
    range.setStart(node, i);
    range.setEnd(node, i + 1);
    const r = range.getBoundingClientRect();
    if (!r.width || !r.height) continue; // a collapsed space
    if (clip && (r.right > clip.right + 1 || r.bottom > clip.bottom + 2)) { cut = true; break; }
    const last = lines[lines.length - 1];
    if (last && Math.abs(last.top - r.top) < r.height / 2) {
      last.text += node.data[i];
      last.right = r.right;
    } else lines.push({ text: node.data[i], left: r.left, right: r.right, top: r.top, height: r.height });
  }
  if (cut && lines.length) lines[lines.length - 1].text = `${lines[lines.length - 1].text.trimEnd()}…`;
  return lines.filter((l) => l.text.trim());
}

// The canvas's shapes in the diagram's own coordinates, and the box they fill. ``flow``: the
// .react-flow element.
export function readCanvas(flow) {
  const view = flow?.querySelector(".react-flow__viewport");
  if (!view) return { shapes: [], box: null };
  const m = new DOMMatrixReadOnly(getComputedStyle(view).transform);
  const k = m.a || 1;
  const o = flow.getBoundingClientRect();
  const X = (v) => (v - o.left - m.e) / k;
  const Y = (v) => (v - o.top - m.f) / k;
  const shapes = [];
  const box = { x: Infinity, y: Infinity, r: -Infinity, b: -Infinity };
  const cover = (x, y, w, h) => {
    box.x = Math.min(box.x, x); box.y = Math.min(box.y, y);
    box.r = Math.max(box.r, x + w); box.b = Math.max(box.b, y + h);
  };
  for (const p of flow.querySelectorAll("path.react-flow__edge-path")) {
    const st = getComputedStyle(p);
    shapes.push({ kind: "path", d: p.getAttribute("d"), stroke: REFERENCE, width: parseFloat(st.strokeWidth) || 1.5,
                  arrow: !!p.getAttribute("marker-end") && p.getAttribute("marker-end") !== "none" });
    const b = p.getBBox();
    cover(b.x, b.y, b.width, b.height);
  }
  const walk = (el, clip) => {
    if (el.matches(".react-flow__handle, button, input, .sr-only")) return;
    const st = getComputedStyle(el);
    if (st.display === "none" || st.visibility === "hidden" || Number(st.opacity) === 0) return;
    const r = el.getBoundingClientRect();
    const [x, y, w, h] = [X(r.left), Y(r.top), r.width / k, r.height / k];
    if (el instanceof SVGSVGElement) {
      const kept = ["fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin"].filter((a) => el.hasAttribute(a))
        .map((a) => ` ${a}="${esc(el.getAttribute(a))}"`).join("");
      shapes.push({ kind: "svg", x, y, w, h, viewBox: el.getAttribute("viewBox") || `0 0 ${w} ${h}`, html: el.innerHTML, color: st.color, attrs: kept });
      return;
    }
    const line = parseFloat(st.borderTopWidth) || 0;
    if (w > 0 && h > 0 && (seen(st.backgroundColor) || line)) {
      shapes.push({ kind: "box", x: x + line / 2, y: y + line / 2, w: w - line, h: h - line, line, dash: st.borderTopStyle === "dashed",
                    r: Math.min(parseFloat(st.borderTopLeftRadius) || 0, Math.min(w, h) / 2),
                    fill: seen(st.backgroundColor) ? st.backgroundColor : null, stroke: outline(st.borderTopColor) });
      cover(x, y, w, h);
    }
    // The In and Out markers are drawn by the style alone: a circle and a word, centred on the node.
    for (const part of ["::before", "::after"]) {
      const ps = getComputedStyle(el, part);
      if (!ps.content || ps.content === "none" || ps.content === "normal") continue;
      const pw = parseFloat(ps.width) || 0;
      const ph = parseFloat(ps.height) || 0;
      const pl = parseFloat(ps.borderTopWidth) || 0;
      if (ps.position === "absolute" && pw && ph && (seen(ps.backgroundColor) || pl)) {
        const at = { x: x + (w - pw) / 2, y: y + (h - ph) / 2 };
        shapes.push({ kind: "box", x: at.x + pl / 2, y: at.y + pl / 2, w: pw - pl, h: ph - pl, line: pl, r: Math.min(parseFloat(ps.borderTopLeftRadius) || 0, Math.min(pw, ph) / 2),
                      fill: seen(ps.backgroundColor) ? ps.backgroundColor : null, stroke: outline(ps.borderTopColor) });
        cover(at.x, at.y, pw, ph);
      }
      const word = ps.content.replace(/^"|"$/g, "");
      if (word) {
        const size = parseFloat(ps.fontSize);
        shapes.push({ kind: "text", text: word, x: x + w / 2, y: y + h / 2 + size * 0.35, w: 0, middle: true, size, weight: ps.fontWeight, fill: ps.color });
      }
    }
    const inside = st.overflowX === "hidden" || st.overflowX === "clip" ? r : clip;
    for (const child of el.childNodes) {
      if (child.nodeType === 1) walk(child, inside);
      else if (child.nodeType === 3 && child.data.trim()) {
        for (const l of linesOf(child, inside)) {
          const at = { x: X(l.left), y: Y(l.top), w: (l.right - l.left) / k, h: l.height / k };
          shapes.push({ kind: "text", text: l.text.trim(), x: at.x, y: at.y + at.h * 0.78, w: at.w, size: parseFloat(st.fontSize), weight: st.fontWeight, fill: st.color });
          cover(at.x, at.y, at.w, at.h);
        }
      }
    }
  };
  for (const node of flow.querySelectorAll(".react-flow__node")) walk(node, null);
  if (!Number.isFinite(box.x)) return { shapes: [], box: null };
  return { shapes, box: { x: box.x, y: box.y, w: box.r - box.x, h: box.b - box.y } };
}
