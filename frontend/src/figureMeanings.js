// What the figures beside a fit mean, in a line each: the panel's own "What do these mean?"
// (components/FigureMeanings.jsx), so the answer is there on a shared page too, where there's no Help
// drawer. General meanings only, never a reading of this fit.
import { LEVEL_TEXT } from "./levels.js";
import { PARAMS } from "./paramLabels.js";

const RANGE = [`${LEVEL_TEXT} two-sided`, `A range worked out so that it holds the true value ${LEVEL_TEXT} of the time.`];
const AT_LEAST = [`At least (${LEVEL_TEXT} one-sided)`, `A lower limit worked out the same way: ${LEVEL_TEXT} of the time the true value is above it.`];
const B10 = ["B10 life", "The age by which 10% have failed. B50, the median life, is the age by which half have."];

const LIFE = {
  weibull: {
    beta: "How the chance of failing changes with age: below 1 it falls, at 1 it stays the same, above 1 it rises.",
    alpha: "The age by which 63% have failed.",
  },
  exponential: { failure_rate: "Failures per unit of running time, the same at every age. The mean life is 1 divided by it." },
  normal: { mu: "The mean life.", sigma: "How far lives spread either side of the mean: about two in three fall within one of these." },
  lognormal: {
    mu: "The mean of the logarithm of life. The Median life row shows it as an age.",
    sigma: "How widely lives spread: the larger it is, the further the longest lives are from the middle.",
  },
};

// [[term, meaning]] for a life model's figures: its own parameters where they're common ones, then the
// words every fit uses. ``intervals``: false on a model typed in, which has none.
export function lifeMeanings(distId, { intervals = true } = {}) {
  const own = LIFE[distId] || {};
  // The shape first: it's the figure that needs saying.
  const names = Object.keys(own);
  return [...names.map((n) => [PARAMS[distId][n][0], own[n]]), B10, ...(intervals ? [AT_LEAST, RANGE] : [])];
}

// The same for a repairable model. ``powerLaw``: its shape β reads against 1 (Crow-AMSAA, Duane).
export function repairableMeanings({ powerLaw = false, intervals = true } = {}) {
  return [
    ["MTBF now", "The average time between failures at the rate the record ends on, not the average over the whole record."],
    ...(powerLaw ? [["Shape β", "How the failure rate changes as time goes on: below 1 failures come slower, at 1 at a steady rate, above 1 faster."]] : []),
    ["Failures so far (MCF)", "The average number of failures each system has had by each time."],
    ...(intervals ? [AT_LEAST, RANGE] : []),
  ];
}
