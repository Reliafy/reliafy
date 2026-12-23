// A diagram's blocks moved together for a phone, where fitting it whole makes its text tiny: the empty columns
// between them are the part a small screen can spare. Only the read-only drawings use it (RbdDiagramView.jsx);
// the saved layout doesn't change.

// Widths as drawn (styles/rbd-canvas.css): the ends are small circles, everything else a box.
const END = 44;
const BOX = 171;
export const GAP = 44; // room for an arrow

const widthOf = (n) => (n.type === "input" || n.type === "output" ? END : BOX);

// The nodes with any empty column wider than `gap` closed to it; what overlaps left to right stays as it was, so
// blocks in a column stay in it.
export function closeColumns(nodes, gap = GAP) {
  const across = [...(nodes || [])].sort((a, b) => a.position.x - b.position.x);
  const moved = new Map();
  let edge = null; // how far right the blocks so far reach
  let shift = 0;
  for (const n of across) {
    if (edge != null && n.position.x - edge > gap) shift += n.position.x - edge - gap;
    edge = Math.max(edge ?? -Infinity, n.position.x + widthOf(n));
    moved.set(n.id, shift);
  }
  return shift ? nodes.map((n) => ({ ...n, position: { ...n.position, x: n.position.x - moved.get(n.id) } })) : nodes;
}
