// The Diagnostics tab's likelihood contour (backend/likelihood_contour.py): the log-likelihood of a
// two-parameter fit over its two parameters, drawn as lines (the 90% joint region's edge in the fit's
// colour, a few other levels as dashed reference lines) with the estimate marked. Pure, so `node --test`
// covers it.
import { paramLabel } from "./paramLabels.js";
import { formatNumber } from "./format.js";
import { fitLine, optimumMarker, referenceLine } from "./plotTheme.js";
import { levelPct } from "./levels.js";

const fmt4 = (v) => formatNumber(v, { sig: 4 });

// "−1" for a level of the log-likelihood below its maximum.
export function levelText(level) {
  return `${formatNumber(level, { sig: 4 })} from the maximum`;
}

// { traces, xTitle, yTitle, finding } for a contour answer (``c.available``), or null.
export function contourFigure(c, distId, unit = "") {
  if (!c?.available) return null;
  const [px, py] = c.params;
  const xTitle = paramLabel(distId, px, unit);
  const yTitle = paramLabel(distId, py, unit);
  const pct = levelPct(c.level);
  const traces = [];
  (c.lines || []).forEach((l, k) => {
    traces.push(referenceLine({
      x: l.x, y: l.y, name: "Log-likelihood contours", legendgroup: "levels", showlegend: k === 0,
      line: { width: 1 }, hoverinfo: "text", text: l.x.map(() => `Log-likelihood ${levelText(l.level)}`),
      hovertemplate: "%{text}<extra></extra>",
    }));
  });
  traces.push(fitLine({
    x: c.region.x, y: c.region.y, name: `${pct} joint region (log-likelihood ${levelText(c.cut)})`,
    hovertemplate: `${xTitle} %{x:,.4~g}, ${yTitle} %{y:,.4~g}<extra>${pct} joint region</extra>`,
  }));
  traces.push(optimumMarker({
    x: [c.estimate[0]], y: [c.estimate[1]], name: "Fitted",
    hovertemplate: `${xTitle} %{x:,.4~g}, ${yTitle} %{y:,.4~g}<extra>fitted</extra>`,
  }));
  const [bx, by] = c.bounds;
  const finding = `Over the ${pct} joint region: ${xTitle} ${fmt4(bx[0])} to ${fmt4(bx[1])}; `
    + `${yTitle} ${fmt4(by[0])} to ${fmt4(by[1])}`;
  return { traces, xTitle, yTitle, finding };
}
