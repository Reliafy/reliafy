// Why a new-model form's main button is still unavailable: the first thing
// missing, in words, shown beside the button (never only a tooltip, which a
// phone can't show). null when nothing is missing.
import { UNIT_MISSING, unitSettled } from "./lifeData.js";

export function whyCantCreate({ name, missing = [], unit }) {
  if (!String(name || "").trim()) return "Name the model first.";
  if (missing.length) {
    const list = missing.length === 1 ? missing[0] : `${missing.slice(0, -1).join(", ")} and ${missing.at(-1)}`;
    return `Enter ${list} (${missing.length === 1 ? "a number" : "numbers"}).`;
  }
  if (!unitSettled(unit)) return UNIT_MISSING;
  return null;
}

// The models "Enter parameters" can build: a plain distribution with parameters to type. The mixture, the
// flexible models, two-clock, counts, covariate and non-parametric models have no fields there (a mixture
// is fitted to data), and the server refuses them from parameters, so they aren't offered.
export function enterableDistributions(dists) {
  return (dists || []).filter((d) => d && d.id !== "best" && !d.covariates && !d.nonparametric && !d.discrete
    && !d.mixture && !d.flexible && !d.two_clock && Array.isArray(d.params) && d.params.length > 0);
}
