// Non-repairable designs side by side (the RBD Calculator's "Compare with
// other designs"): each design's reliability at the time asked about, MTTF and
// B-lives, every one from the same exact analysis the Calculator runs —
// R(t) is the analysis' own value at the time (``evaluate_at``), not read off
// a curve. Display only: every number comes from the server.

// Single points of failure: the server's count (``single_points``), which leaves out a block
// drawn with copies (parallel ×n, standby, load-sharing): a cut set of one node, but one copy
// failing doesn't take the system down. An older result without it: the cut sets of one.
export function singlePoints(structure) {
  if (Array.isArray(structure?.single_points)) return structure.single_points.length;
  return (structure?.min_cut_sets || []).filter((s) => s.length === 1).length;
}

// One design's row from its analysis result.
// ``anyTime``: compared without a running time (this diagram's blocks are all one-shot), so a design
// whose reliability depends on one has none to show.
export function designRow(name, result, { id = null, current = false, anyTime = false } = {}) {
  const imp = result?.importance || {};
  return {
    id,
    name,
    current,
    reliability: imp.time_basis === "given" && Number.isFinite(imp.reliability) && !(anyTime && !result?.any_time) ? imp.reliability : null,
    needsTime: anyTime && !result?.any_time,
    mttf: Number.isFinite(result?.mttf) ? result.mttf : null,
    b10: Number.isFinite(result?.blife?.b10) ? result.blife.b10 : null,
    b50: Number.isFinite(result?.blife?.b50) ? result.blife.b50 : null,
    unit: result?.unit || "",
    singlePoints: singlePoints(result?.structure),
  };
}

// The id of the row with the highest value of ``key`` (null on a tie for
// first, or with fewer than two values).
export function bestOf(rows, key) {
  const vals = rows.filter((r) => r[key] != null);
  if (vals.length < 2) return null;
  const top = Math.max(...vals.map((r) => r[key]));
  const winners = vals.filter((r) => Math.abs(r[key] - top) <= 1e-12 * Math.max(1, Math.abs(top)));
  return winners.length === 1 ? (winners[0].id ?? winners[0].name) : null;
}

// Whether two diagrams' time units differ (their figures can't be compared as numbers).
export const unitClash = (rows) => new Set(rows.map((r) => (r.unit || "").trim().toLowerCase())).size > 1;

// The covariate values a design is worked out at: this diagram at the Calculator's (the values its
// own result shows), a saved design at its covariates' defaults (``{}``: the server fills them).
export const covariatesFor = (current, covariates) =>
  current && covariates && typeof covariates === "object" ? covariates : {};
