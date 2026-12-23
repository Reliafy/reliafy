// A regression with one category, drawn over its data (GET /models/{id}/group-curves): each group's curve
// from the model as a line, the group's own estimate with no distribution assumed as steps, in one colour.
// Pure, so the tests can hold it; the picture is GroupCurvesCheck in components/model/GroupCurves.jsx.

export const MAX_GROUPS = 6; // backend/services/group_curves.py's

// Whether the model has the one category to split its data by (the server checks the same).
export function oneCategory(result) {
  const fields = result?.functions?.covariates || [];
  const n = fields.length === 1 ? (fields[0].options || []).length : 0;
  return !result?.tvc && n >= 2 && n <= MAX_GROUPS;
}

export function groupTraces(groups, colors, unit = "") {
  const u = unit ? ` ${unit}` : "";
  return (groups || []).flatMap((g, i) => {
    const color = colors[i % colors.length];
    return [
      { type: "scatter", mode: "lines", x: g.data.x, y: g.data.R, name: `${g.group}: the data`, legendgroup: g.group, showlegend: false,
        line: { color, width: 1.25, shape: "hv" }, opacity: 0.7, hovertemplate: `%{x:,.4~g}${u}: R=%{y:.3f}<extra>${g.group}, the data</extra>` },
      { type: "scatter", mode: "lines", x: g.model.x, y: g.model.R, name: g.group, legendgroup: g.group,
        line: { color, width: 2.5 }, hovertemplate: `%{x:,.4~g}${u}: R=%{y:.3f}<extra>${g.group}, the model</extra>` },
    ];
  });
}

// The largest gap between a group's curve and its data, at the ages its data steps: "Largest gap: 0.081,
// coastal at 400 km". The steps are read just before and just after each drop, as the curve passes between.
export function largestGap(groups) {
  let worst = null;
  for (const g of groups || []) {
    const { x: mx, R: mr } = g.model;
    const at = (t) => {
      let k = mx.findIndex((v) => v >= t);
      if (k < 0) k = mx.length - 1;
      if (k === 0) return mr[0];
      const [x0, x1, y0, y1] = [mx[k - 1], mx[k], mr[k - 1], mr[k]];
      return y0 == null || y1 == null ? null : y0 + ((y1 - y0) * (Math.min(t, x1) - x0)) / (x1 - x0 || 1);
    };
    for (let k = 1; k < g.data.x.length; k += 1) {
      const m = at(g.data.x[k]);
      if (m == null) continue;
      const gap = Math.max(0, g.data.R[k] - m, m - g.data.R[k - 1]);
      if (!worst || gap > worst.gap) worst = { group: g.group, at: g.data.x[k], gap };
    }
  }
  return worst;
}
