// A new fit's set-up on a dataset (the Model step's choices: the model, its options, the covariates, the
// prior, the unit typed), kept for this browser tab so that Back, a reload or picking the dataset again
// brings it back (typedMemory.js, as the calculators do). Kept with the reading it was made on: read another
// way, the columns it names may not be there. Gone once the model is saved, or on Start again.
import { keepTyped, lastTyped } from "./typedMemory.js";

const keyOf = (datasetId) => (datasetId ? `fit:${datasetId}` : null);
// Blanks dropped: an option ticked and unticked again is no choice.
const bare = (v) => {
  if (v == null || v === false || v === "") return null;
  if (typeof v !== "object") return v;
  if (Array.isArray(v)) return v.length ? v.map(bare) : null;
  const some = Object.keys(v).sort().map((k) => [k, bare(v[k])]).filter(([, x]) => x !== null);
  return some.length ? some : null;
};
export const sameSetup = (a, b) => JSON.stringify(bare(a)) === JSON.stringify(bare(b));

// What the address asks a fit for (fitAsks), as text; "" for a plain one.
export const askedText = (asks) => (asks?.distribution || asks?.options ? JSON.stringify([asks.distribution, asks.options]) : "");

// The part of a reading (fitFromReading) a set-up is made on: the columns it names.
export const setupReading = (r) => (r ? [r.mapping, r.z, r.itemTimeline] : null);

// Keep ``setup`` for the dataset, or forget it when it's what the step starts on (``start``: its fields).
// ``on``: { reading, asked }, the reading it was made on and what the address asked for then.
export function keepFitSetup(datasetId, setup, start, on, store) {
  const key = keyOf(datasetId);
  if (!key) return;
  const chosen = Object.keys(setup).some((k) => !sameSetup(setup[k], start?.[k]));
  if (chosen) keepTyped(key, { setup, reading: JSON.stringify(on.reading), asked: on.asked || "" }, store);
  else forgetFitSetup(datasetId, store);
}

// The set-up kept for the dataset, or null: none, made on another reading, or the address asks for a fit
// of its own that this one wasn't begun from.
export function keptFitSetup(datasetId, on, store) {
  const kept = lastTyped(keyOf(datasetId), store);
  if (!kept.setup || kept.reading !== JSON.stringify(on.reading)) return null;
  return !on.asked || kept.asked === on.asked ? kept.setup : null;
}

// Whether the set-up as it is now would come back.
export const isSetupKept = (datasetId, setup, on, store) => {
  const kept = keptFitSetup(datasetId, on, store);
  return !!kept && sameSetup(kept, setup);
};

export function forgetFitSetup(datasetId, store) {
  const key = keyOf(datasetId);
  if (key && lastTyped(key, store).setup) keepTyped(key, {}, store);
}

// The page's address while a dataset is being fitted: it names the dataset, so Back and a reload open on
// that fit rather than on the first question. What else the address carries (?then=) stays.
export function fitAddress({ pathname, search }, datasetId) {
  const q = new URLSearchParams(search);
  if (q.get("dataset") === String(datasetId)) return pathname + search;
  for (const k of ["mode", "auto", "dist", "how", "points"]) q.delete(k);
  q.set("dataset", datasetId);
  return `${pathname}?${q}`;
}
