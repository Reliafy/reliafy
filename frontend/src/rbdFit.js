// Where a diagram drawn read-only opens (RbdDiagramView.jsx).

// Full screen on a phone, a wide diagram fitted whole is 4 px text. Below this zoom (about 12 px block
// names) it opens at its start instead, to drag along; the fit button shows it whole.
export const READABLE = 0.6;
const PHONE = 720;
const EDGE = 16;

// The view {x, y, zoom} to open at, or null to fit the whole diagram: `bounds` is the blocks' box in
// the diagram's own units, `box` the canvas on screen.
export function readableStart(bounds, box) {
  if (!(box?.width > 0) || box.width > PHONE || !(bounds?.width > 0)) return null;
  const whole = Math.min(box.width / bounds.width, box.height / bounds.height);
  if (whole >= READABLE) return null;
  return {
    x: EDGE - bounds.x * READABLE,
    y: box.height / 2 - (bounds.y + bounds.height / 2) * READABLE,
    zoom: READABLE,
  };
}

// How tall a read-only canvas `width` wide needs to be for the blocks in it: a short, wide diagram had a tall
// box, most of it empty, and its reader scrolled past that to the answer. `bounds` is the blocks' box in the
// diagram's own units; `room` is kept above and below them, for the zoom buttons. Null when there's nothing to measure.
export function fittedHeight(bounds, width, { min = 160, max = 640, room = 48 } = {}) {
  if (!(width > 0) || !(bounds?.width > 0) || !(bounds?.height > 0)) return null;
  const zoom = Math.min(1, width / (bounds.width * 1.04));
  return Math.round(Math.min(max, Math.max(min, bounds.height * zoom + room * 2)));
}
