import Plotly from "plotly.js-basic-dist-min";

// Draw a chart at another size, there and then: paper is narrower than the window, and the browser
// doesn't wait for a drawing before it prints. Returns what puts the chart back at its box's size
// (call it once the box has its own size again), or null for a chart not drawn yet.
export function drawChartAt(el, { width, height }) {
  if (!el?._fullLayout) return null;
  const was = { width: el.layout?.width ?? null, height: el.layout?.height ?? null };
  const draw = (size) => { Plotly.relayout(el, size)?.catch?.(() => {}); };
  draw({ width, height });
  return () => { if (el.isConnected) draw({ ...was, autosize: true }); };
}
