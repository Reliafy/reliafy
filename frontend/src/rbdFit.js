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
