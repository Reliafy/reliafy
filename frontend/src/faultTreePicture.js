// The fault tree as a picture to hand over: the tree as it's drawn on the page (folded gates stay
// folded), on white, with its name and the top event's probability above it. SVG text built here, so
// it needs no server and nothing saved; savePicture makes the PNG from it. Tested in
// faultTreePicture.test.js.
import { saveBlob } from "./download.js";
import { formatProbability } from "./format.js";
import { AXIS, CATEGORY, INK, MUTED, REFERENCE, SURFACE, chartFileName } from "./plotTheme.js";
import { AND_PATH, LEVEL_H, NODE_W, OR_PATH } from "./faultTreeLayout.js";

const FONT = "Arial, Helvetica, sans-serif";
const TITLE = 16;
const SMALL = 13.5;
const LINE = 20;
const MARGIN = 24;
const HEAD = 64;
const PINK = CATEGORY.pink; // a common-cause group's shared cause, as on the page

const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

// A name over up to three lines of its box; a longer one ends in "…".
export function wrapWords(text, chars = 18, lines = 3) {
  const out = [""];
  for (let word of String(text ?? "").trim().split(/\s+/)) {
    while (word) {
      const last = out[out.length - 1];
      const room = chars - (last ? last.length + 1 : 0);
      if (word.length <= room) {
        out[out.length - 1] = last ? `${last} ${word}` : word;
        word = "";
      } else if (last) out.push("");
      else {
        out[out.length - 1] = word.slice(0, chars);
        word = word.slice(chars);
        if (word) out.push("");
      }
    }
  }
  if (out.length <= lines) return out;
  return [...out.slice(0, lines - 1), `${out[lines - 1].slice(0, chars - 1)}…`];
}

const words = (x, y, text, { size = SMALL, weight = 400, fill = INK, anchor = "middle" } = {}) =>
  `<text x="${x}" y="${y}" font-size="${size}" font-weight="${weight}" fill="${fill}" text-anchor="${anchor}">${esc(text)}</text>`;

function symbol(kind, gate, x, y, dashed) {
  const line = `fill="${SURFACE}" stroke="${MUTED}" stroke-width="1.6"${dashed ? ' stroke-dasharray="3 2"' : ""}`;
  const path = (d, more = line) => `<path d="${d}" ${more}/>`;
  const bare = `fill="none" stroke="${MUTED}" stroke-width="1.6"`;
  let body;
  if (kind === "and") body = path(AND_PATH);
  else if (kind === "pand") body = path(AND_PATH) + path("M5 27 L41 27", bare);
  else if (kind === "not") body = `${path("M5 34 Q23 24 41 34 Q40 17 23 8 Q6 17 5 34 Z")}<circle cx="23" cy="4.5" r="3.5" ${line}/>`;
  else if (kind === "spare") body = path("M5 4 L41 4 L41 34 L5 34 Z") + path("M14 20 L32 20 L32 34 L14 34 Z");
  else if (kind === "seq") body = path("M5 4 L41 4 L41 34 L5 34 Z") + path("M12 19 L32 19 M27 14 L32 19 L27 24", bare);
  else body = path(OR_PATH) + (kind === "vote" ? words(23, 26, `${gate.k}/${gate.inputs.length}`, { size: 12, weight: 600 }) : "");
  return `<g transform="translate(${x - 23} ${y})">${body}</g>`;
}

// One node: its box, stem and symbol. Gives back where its inputs hang from.
function drawNode(n, x, y, textOf) {
  const cx = x + NODE_W / 2;
  if (n.kind === "more") {
    return { svg: `<rect x="${x}" y="${y}" width="${NODE_W}" height="44" rx="6" fill="${SURFACE}" stroke="${REFERENCE}" stroke-dasharray="4 3"/>`
      + words(cx, y + 28, `+${n.count} more`, { size: TITLE }), foot: y + 44 };
  }
  const gate = n.kind === "gate" ? n.gate : null;
  const shared = !gate && n.event.node_type === "ccf";
  const { title, sub } = gate ? textOf(gate) : { title: n.event.label, sub: null };
  const lines = wrapWords(title);
  const under = sub ? wrapWords(sub, 26, 2) : [];
  const h = Math.max(62, 14 + lines.length * LINE + under.length * 16 + 20);
  const p = formatProbability(gate ? gate.probability : n.event.probability);
  let svg = `<rect x="${x}" y="${y}" width="${NODE_W}" height="${h}" rx="6" fill="${SURFACE}" stroke="${gate?.role === "top" ? INK : shared ? PINK : REFERENCE}" stroke-width="${gate?.role === "top" ? 1.6 : 1}"/>`;
  let ty = y + (h - (lines.length * LINE + under.length * 16 + 20)) / 2 + 15;
  for (const l of lines) { svg += words(cx, ty, l, { size: TITLE, weight: 600 }); ty += LINE; }
  for (const l of under) { svg += words(cx, ty - 3, l, { fill: MUTED, size: 12 }); ty += 16; }
  svg += words(cx, ty, gate ? `${gate.id}   P = ${p}` : `P = ${p}`, { fill: MUTED });
  const at = y + h + 8;
  svg += `<path d="M${cx} ${y + h} V${at}" stroke="${REFERENCE}" fill="none"/>`;
  if (gate) {
    svg += symbol(gate.kind, gate, cx, at, n.collapsed);
    if (n.collapsed) svg += words(cx, at + 50, `+${n.hidden} below`, { size: 12, fill: MUTED });
    return { svg, foot: at + 34 };
  }
  svg += `<circle cx="${cx}" cy="${at + 12}" r="12" fill="${SURFACE}" stroke="${shared ? PINK : MUTED}" stroke-width="1.6"/>`;
  if (shared) svg += words(cx, at + 16, "CC", { size: 11, weight: 600, fill: PINK });
  return { svg, foot: at + 24 };
}

// ``placed``: faultTreeLayout.js layout(root). ``textOf(gate)``: { title, sub }. ``heading`` and
// ``answer``: the two lines above the tree. Gives { svg, width, height }.
export function faultTreeSvg(placed, { textOf, heading, answer }) {
  const minX = Math.min(...placed.map((p) => p.x));
  const maxX = Math.max(...placed.map((p) => p.x + NODE_W));
  const depth = Math.max(...placed.map((p) => p.y)) / LEVEL_H;
  const least = Math.max(maxX - minX, 9 * Math.max(String(heading).length, String(answer).length));
  const width = Math.ceil(least + 2 * MARGIN);
  const height = Math.ceil(HEAD + (depth + 1) * LEVEL_H + 2 * MARGIN);
  const dx = MARGIN - minX;
  const dy = MARGIN + HEAD;
  const feet = new Map();
  const boxes = placed.map(({ n, x, y }) => {
    const { svg, foot } = drawNode(n, x + dx, y + dy, textOf);
    feet.set(n.key, { x: x + dx + NODE_W / 2, top: y + dy, foot });
    return svg;
  });
  const lines = placed.flatMap(({ n }) => n.children.map((c) => {
    const from = feet.get(n.key);
    const to = feet.get(c.key);
    const bus = to.top - 12;
    return `<path d="M${from.x} ${from.foot} V${bus} H${to.x} V${to.top}" fill="none" stroke="${AXIS}" stroke-width="1.4"/>`;
  }));
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" font-family="${FONT}">`
    + `<title>${esc(heading)}</title><rect width="100%" height="100%" fill="${SURFACE}"/>`
    + words(MARGIN, MARGIN + 18, heading, { size: 18, weight: 600, anchor: "start" })
    + words(MARGIN, MARGIN + 40, answer, { size: 14, fill: MUTED, anchor: "start" })
    + lines.join("") + boxes.join("") + "</svg>";
  return { svg, width, height };
}

// How much larger than drawn a PNG is made: twice, less where a browser's canvas couldn't hold it.
export function pngScale(width, height) {
  return Math.min(2, 16000 / Math.max(width, height), Math.sqrt(1e8 / (width * height)));
}

// Save the picture as an SVG (print, editing) or a PNG (slides, Word).
export async function savePicture({ svg, width, height }, title, format) {
  const blob = new Blob([svg], { type: "image/svg+xml" });
  if (format === "svg") return saveBlob(blob, chartFileName(title, "svg"), { append: true, revokeAfterMs: 10000 });
  const url = URL.createObjectURL(blob);
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    const canvas = document.createElement("canvas");
    const scale = pngScale(width, height);
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    const ctx = canvas.getContext("2d");
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    const png = await new Promise((resolve) => { canvas.toBlob(resolve, "image/png"); });
    if (png) saveBlob(png, chartFileName(title, "png"), { append: true, revokeAfterMs: 10000 });
    return undefined;
  } finally {
    URL.revokeObjectURL(url);
  }
}
