// The prior of a fit with a prior ("Fit a life model…" on the Explorer's Modelling tab,
// fitDialog.js): how much to trust it, and a saved model, typed numbers or a B10 as the request
// takes them. The arithmetic is the server's (backend/services/bayes_life.py, SurPyval's fit_bayes).

import { numberEntryError, readEntry } from "./modelPickerSource.js";

// How much to trust the baseline: the words, and the prior width each means (the server's TRUST).
export const TRUST_CHOICES = [
  { value: "close", label: "Trust it closely", within: 0.1, weight: 1.0 },
  { value: "guide", label: "Use it as a guide", within: 0.3, weight: 0.5 },
  { value: "start", label: "Only a starting point", within: 0.6, weight: 0.2 },
];

// What a choice means, said beside it before the fit: how close the typed numbers are held and, for a
// rate, the failures that is worth beside the data's own (a rate from n failures is uncertain by 1/√n on
// the log scale: bayes_life.prior_failures). A saved model counts as a share of its own evidence.
const Z90 = 1.6448536269514722;
export function trustMeans(trust, kind, dist) {
  const t = TRUST_CHOICES.find((c) => c.value === trust);
  if (!t) return null;
  if (kind === "model") return `Counts as ${{ 1: "all", 0.5: "half", 0.2: "a fifth of" }[t.weight]} its own evidence.`;
  if (kind !== "params") return null;
  const failures = Math.round((Z90 / Math.log(1 + t.within)) ** 2);
  return `${dist === "exponential" ? "The rate" : "Each number"} within about ${Math.round(t.within * 100)}%`
    + (dist === "exponential" ? `: weighs as much as about ${failures} failures.` : ".");
}

// Typed prior numbers as the data's unit has them: a rate or a time also with its own ("3e-6 per hour").
const KIND = { alpha: "time", failure_rate: "rate" };
export const priorNames = (dist) => ({ weibull: ["alpha", "beta"], exponential: ["failure_rate"], lognormal: ["mu", "sigma"] }[dist] || []);
export const priorEntry = (name, text, unit) => readEntry(text, unit, KIND[name] || null);
export const priorEntryError = (name, text, unit) => numberEntryError(text, unit, KIND[name] || null);

const n = (v) => (v === "" || v == null ? null : Number(v));

// The baseline the server takes, from the form's state; null while it's incomplete.
export function baselineOf(s) {
  if (s.kind === "class") return null; // the server's default: the position class's model
  if (s.kind === "model") return s.modelId ? { model_id: s.modelId } : null;
  if (s.kind === "params") {
    const params = priorNames(s.distribution).map((k) => ({ name: k, value: priorEntry(k, s.params?.[k], s.unit)?.value }));
    if (params.some((p) => !Number.isFinite(p.value))) return null;
    return { distribution: s.distribution, unit: s.unit, params };
  }
  const v = n(s.b10?.value), lo = n(s.b10?.low), hi = n(s.b10?.high);
  if (![v, lo, hi].every(Number.isFinite) || !(lo < v && v < hi)) return null;
  // A shape range only when one was given (a datasheet's "shape 1.5 to 2.5"):
  // otherwise the server assumes a wide one and says so in the prior's name.
  const slo = n(s.shape?.low), shi = n(s.shape?.high);
  const shape = Number.isFinite(slo) && Number.isFinite(shi) ? { shape: { low: slo, high: shi } } : {};
  return { b10: { value: v, low: lo, high: hi }, ...shape, unit: s.unit };
}
