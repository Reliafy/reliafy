// How a life model was fitted, in words: the method and where the probability plot's points sit, for
// the panel beside the plot and the picture saved from it; and the address that fits the same data by
// the other of the two methods people are taught. Pure, tested in fitMethods.test.js.
//
//   /models/new?dataset=<id>&dist=weibull&how=MPP&points=Median
import { formatBound, formatNumber } from "./format.js";
import { PARAMS, paramLabel } from "./paramLabels.js";
import { unitInText } from "./components/unitText.js";

const NAMES = {
  MLE: "Maximum likelihood",
  MPP: "Probability plot",
  MPS: "Maximum product spacing",
  MSE: "Mean square error",
  MOM: "Method of moments",
};

// SurPyval's names for the plotting positions, as the fit's own list words them.
const POINTS = { Median: "Median ranks (Benard)", Mean: "Mean ranks (Herd-Johnson)", Hazen: "Hazen (midpoint)" };

export const fitMethodName = (how) => NAMES[how || "MLE"] || how;

// Where the plotted points sit: "Nelson-Aalen", "Median ranks (Benard)"; null on a model saved before
// its plot said.
export function pointsName(plot) {
  const m = plot?.empirical?.method;
  return m ? POINTS[m] || m : null;
}

// The panel's "Fit method" row, for a plain distribution fitted to data; null for the rest (entered
// parameters, a Bayesian update, a regression), which say what they are elsewhere.
export function fitMethodOf(result) {
  if (result?.kind !== "distribution" || result.params_only || result.rate_evidence) return null;
  if (["bayesian_update", "library"].includes(result.method) || !result.plot) return null;
  return result.options?.how || "MLE";
}

// The address that fits the same dataset the other way: by probability plot with median ranks, as
// drawn by hand, for a maximum-likelihood fit; by maximum likelihood for the rest. Null without the
// dataset, or for a fit with settings of its own the other wouldn't have.
export function otherMethodLink(result, datasetId) {
  const how = fitMethodOf(result);
  const o = result?.options || {};
  if (!how || !datasetId || result.mixture > 1 || o.offset || o.lfp || o.zi || o.fixed || !PARAMS[result.distribution_id]) return null;
  const q = new URLSearchParams({ dataset: datasetId, dist: result.distribution_id });
  if (how === "MLE") { q.set("how", "MPP"); q.set("points", "Median"); }
  return { to: `/models/new?${q}`, label: how === "MLE" ? "Fit by probability plot" : "Fit by maximum likelihood" };
}

// What a new fit's address asks for: its distribution and fit options, or null for each.
export function fitAsks(query) {
  const q = new URLSearchParams(query || "");
  const how = q.get("how");
  const points = q.get("points");
  return {
    distribution: PARAMS[q.get("dist")] ? q.get("dist") : null,
    options: how && how !== "MLE" && NAMES[how]
      ? { how, ...(how === "MPP" && points && points !== "Nelson-Aalen" ? { heuristic: points } : {}) } : null,
  };
}

// The lines under the title of a saved probability plot: the parameters to four figures and the B10
// life, then the data, the method and where the points sit, so the picture stands on its own.
export function plotCaption(result, { data = "" } = {}) {
  const unit = unitInText(result?.unit);
  const u = unit ? ` ${unit}` : "";
  const four = (v) => formatNumber(v, { sig: 4 });
  const params = result?.mixture > 1 ? [] : (result?.params || []).map((p) =>
    `${paramLabel(result.distribution_id, p.name, result.unit)} ${four(p.value)}`);
  const b10 = (result?.life?.b_lives || []).find((b) => b.label === "B10");
  const life = b10?.value != null && !b10.between
    ? `B10 life ${four(b10.value)}${u}${b10.lower != null && result.life.confidence
      ? ` (${formatBound(null, { lower: b10.lower }, { side: "lower", level: result.life.confidence })})` : ""}` : null;
  const how = fitMethodOf(result);
  const points = pointsName(result?.plot);
  return [
    [result?.distribution, ...params, life].filter(Boolean).join(" · "),
    [data, how && fitMethodName(how), points && `points: ${points}`].filter(Boolean).join(" · "),
  ].filter(Boolean);
}
