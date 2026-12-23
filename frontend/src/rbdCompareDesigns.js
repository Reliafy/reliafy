// The RBD Calculator's "Compare with other designs": what each design is worked out at, and what
// its figures (reportDesigns.js designOf) don't say. Display only: every number comes from the server.

// Single points of failure: the server's count (``single_points``), which leaves out a block
// drawn with copies (parallel ×n, standby, load-sharing): a cut set of one node, but one copy
// failing doesn't take the system down. An older result without it: the cut sets of one.
export function singlePoints(structure) {
  if (Array.isArray(structure?.single_points)) return structure.single_points.length;
  return (structure?.min_cut_sets || []).filter((s) => s.length === 1).length;
}

// Whether two diagrams' time units differ (their figures can't be compared as numbers).
export const unitClash = (rows) => new Set(rows.map((r) => (r.unit || "").trim().toLowerCase())).size > 1;

// The covariate values a design is worked out at: this diagram at the Calculator's (the values its
// own result shows), a saved design at its covariates' defaults (``{}``: the server fills them).
export const covariatesFor = (current, covariates) =>
  current && covariates && typeof covariates === "object" ? covariates : {};
