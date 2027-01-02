// A regression model's own assumption checks (diagnostics.model_checks, from
// SurPyval's diagnose()) as rows for the Diagnostics tab. Pure functions, so
// `node --test` covers them.

import { termName } from "./modelFrame.js";

import { formatDecimals, formatNumber, roundSig } from "./format.js";
// "p = 0.012", "p < 0.001", or "" when the check has no p-value.
// A test's significance level as a threshold: 0.09999999999999998 → "p < 0.1".
export function pBelowText(level) {
  const v = Number(level);
  if (level == null || !Number.isFinite(v) || v <= 0) return "";
  return `p < ${roundSig(v, 3)}`;
}

export function pText(p) {
  if (p == null || !Number.isFinite(Number(p))) return "";
  const v = Number(p);
  return v < 0.001 ? "p < 0.001" : `p = ${formatDecimals(v, { min: v < 0.01 ? 4 : 3, max: v < 0.01 ? 4 : 3 })}`;
}

// The table rows, problems first (fail, then borderline, then passing),
// keeping SurPyval's order within each.
export function checkRows(mc) {
  const rank = { fail: 0, warn: 1, ok: 2 };
  return (mc?.rows || [])
    .map((r, i) => ({
      key: `${r.check}-${(r.covariates || []).join("+")}-${i}`,
      title: r.title,
      covariates: (r.covariates || []).map((c) => termName(c).label).join(", "),
      statistic: Number.isFinite(r.statistic) ? formatNumber(r.statistic, { sig: 3 }) : "",
      p: pText(r.p),
      detail: r.detail,
      // Several rows share a check (calibration at three times): say which.
      sub: r.check === "calibration" && r.test ? `${r.test}: ${r.detail}` : r.detail,
      order: rank[r.verdict] ?? 3,
      i,
    }))
    .sort((a, b) => a.order - b.order || a.i - b.i);
}

// A test's figure for a check card's head: its statistic (with its symbol) and its p-value,
// "χ² 3.21 · p = 0.201"; null when the test gave neither. Numbers only, never a reading.
// ``fmtP`` writes the p-value the way the card's own line does (default pText).
export function checkFigure({ symbol = "", statistic = null, p = null, fmtP = pText } = {}) {
  const parts = [];
  if (statistic != null && Number.isFinite(Number(statistic))) {
    parts.push(`${symbol ? `${symbol} ` : ""}${formatNumber(Number(statistic), { sig: 3 })}`);
  }
  const pt = p != null && Number.isFinite(Number(p)) ? fmtP(Number(p)) : "";
  if (pt) parts.push(pt);
  return parts.length ? parts.join(" · ") : null;
}

// The model's own test of proportional hazards, for the panel whose test (Grambsch-Therneau) needs exact failure
// times: { available, test, global: { p }, alpha, flagged } in that test's shape, or null without one.
export function ownHazardsTest(mc) {
  const rows = (mc?.rows || []).filter((r) => r.check === "proportional_hazards" && Number.isFinite(r.p));
  if (!rows.length) return null;
  const joint = (r) => /\(GLOBAL\)/.test(r.test || "");
  const alpha = mc.alpha ?? 0.05;
  return {
    available: true, alpha, global: { p: (rows.find(joint) || rows[0]).p },
    test: String(rows[0].test || "").split(" of ")[0],
    flagged: rows.filter((r) => !joint(r) && r.p < alpha).map((r) => (r.covariates || []).map((c) => termName(c).label).join(", ")),
  };
}
