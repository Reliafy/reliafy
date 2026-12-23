// "Adjust for conditions…" (backend/services/model_adjust.py): a life model with a known hazard ratio
// (SurPyval's hr: hr times the hazard at every age, R(t) = R0(t) ** hr) or a known factor on its life
// (every life k times as long, R(t) = R0(t / k)); the same shape either way. The numbers
// (B10 and mean life before and after, their bounds) come from the server; this file reads the
// form and words the answer. Pure, so `node --test` covers it.

import { fmt, unitOne } from "./explorerModels.js";
import { formatBound, formatWithUnit } from "./format.js";
import { LEVEL_TEXT } from "./levels.js";
import { ungroup } from "./typedNumber.js";
import { unitInText } from "./components/unitText.js";

// Can this saved model be adjusted? A single-distribution life model with parameters; null when it
// can, else why not (the server says the same in full).
export function adjustableWhy(model) {
  const r = model?.results;
  if (!model || !r) return "The model isn't loaded yet.";
  if (model.kind !== "distribution" || r.kind !== "distribution") return "Only a single-distribution life model can be adjusted.";
  if (r.distribution_id === "mixture" || r.method === "bayesian_update" || (model.spec || {}).method === "bayesian_update")
    return "Only a single-distribution life model can be adjusted.";
  if (!(r.params || []).length) return "This model has no distribution parameters to adjust.";
  if (r.no_finite_maximum) return "This fit has no finite maximum: refit it first.";
  return null;
}

// Whether its life can be made k times as long: any distribution but the Beta, whose lives run from 0 to 1
// (the server's life_scale_note, so the choice is offered before a preview comes back).
export function canScaleLife(results) {
  return String(results?.distribution_id || "").toLowerCase() !== "beta";
}

const plain = (text) => {
  const raw = ungroup(String(text ?? "").trim());
  return raw === "" ? null : Number(raw);
};

// The form as the request's fields: {hazardRatio}, or {lifeScale} (and the {reason} the temperatures give),
// or {error} in words, with ``waiting`` while a box is still blank.
export function adjustRequest(mode, form) {
  if (mode === "temperature") return temperatureRequest(form || {});
  const v = plain(form);
  if (v == null) {
    return { waiting: true, error: mode === "life" ? "Enter how many times as long it lasts, e.g. 0.67 or 8." : "Enter a hazard ratio, e.g. 1.5." };
  }
  if (!Number.isFinite(v) || v <= 0) {
    return { error: mode === "life" ? "Enter a number above 0, e.g. 0.67 or 8." : "Enter a hazard ratio above 0, e.g. 1.5 for harsher conditions." };
  }
  if (v < 0.001 || v > 1000) return { error: `Enter a ${mode === "life" ? "number" : "hazard ratio"} between 0.001 and 1,000.` };
  return mode === "life" ? { lifeScale: v } : { hazardRatio: v };
}

// An ageing test's usual assumption: the failure rate multiplies by ``times`` for every ``step`` °C, so a
// life at ``tested`` lasts times^((tested − used) / step) times as long at ``used`` (2 for every 10 °C,
// from 55 °C to 25 °C: 2^3 = 8). A factor assumed, not fitted; the reason keeps how it was worked out.
export function temperatureRequest({ tested, used, times = "2", step = "10" }) {
  const [t, u, q, d] = [tested, used, times, step].map(plain);
  if ([t, u, q, d].some((v) => v == null)) return { waiting: true, error: "Enter both temperatures." };
  if (![t, u, q, d].every(Number.isFinite)) return { error: "Enter each as a number." };
  if (t < -273.15 || u < -273.15) return { error: "Enter temperatures in °C." };
  if (!(q > 1)) return { error: "Enter how many times the rate multiplies by, above 1 (2: it doubles)." };
  if (!(d > 0)) return { error: "Enter a step above 0 °C, e.g. 10." };
  const k = q ** ((t - u) / d);
  if (!(k >= 0.001 && k <= 1000)) return { error: "That is a factor outside 0.001 to 1,000: check the temperatures." };
  const how = q === 2 ? "doubles" : `multiplies by ${fmt(q)}`;
  return { lifeScale: k, reason: `Rate ${how} every ${fmt(d)} °C, from ${fmt(t)} °C to ${fmt(u)} °C` };
}

// Where the factor comes from, as kept with the new model: how the temperatures gave it, always, and what
// was typed beside it ("Rate doubles every 10 °C, from 55 °C to 25 °C (protocol CR-118)"). null for neither.
export function reasonKept(worked, typed) {
  const own = String(typed ?? "").trim().replace(/\.$/, "");
  return worked && own ? `${worked} (${own})` : worked || own || null;
}

// "1.5 times the hazard: harsher conditions, failures come sooner."
export function ratioWords(hr) {
  const x = Number(hr);
  if (!Number.isFinite(x)) return "";
  if (Math.abs(x - 1) < 1e-9) return "The same hazard: nothing changes.";
  return x > 1
    ? `${fmt(x)} times the hazard at every age: harsher conditions, so failures come sooner.`
    : `${fmt(x)} times the hazard at every age: milder conditions, so failures come later.`;
}

// "8 times as long: 1 day in the original is 8 days here."
export function scaleWords(k, unit) {
  const x = Number(k);
  if (!Number.isFinite(x) || !(x > 0)) return "";
  if (Math.abs(x - 1) < 1e-9) return "The same life: nothing changes.";
  const one = unit ? ` 1 ${unitOne(unit)} in the original is ${fmt(x)} ${unitInText(unit)} here.` : "";
  return `Every life is ${fmt(x)} times as long here.${one}`;
}

// One figure with its bound, for the before-and-after table: "325 h (at least 190, 90% one-sided)".
export function withLower(value, lower, unit) {
  if (value == null) return "—";
  return formatBound(value, { lower }, { side: "lower", unit: unit || "", form: "sentence", fmt });
}

// The before-and-after rows of a preview: [{label, before, after, change}], change as "−18%".
export function compareRows(preview) {
  if (!preview) return [];
  const unit = preview.unit ? String(preview.unit).toLowerCase() : "";
  const change = (a, b) => {
    if (a == null || b == null || !(Number(a) > 0)) return "—";
    const pct = (Number(b) / Number(a) - 1) * 100;
    if (Math.abs(pct) < 0.05) return "0%";
    return `${pct > 0 ? "+" : "−"}${fmt(Math.abs(pct))}%`;
  };
  const { before = {}, after = {} } = preview;
  return [
    { id: "b10", label: "B10 life", before: withLower(before.b10, before.b10_lower, unit),
      after: withLower(after.b10, after.b10_lower, unit), change: change(before.b10, after.b10) },
    { id: "mean", label: "Mean life", before: withLower(before.mean, before.mean_lower, unit),
      after: withLower(after.mean, after.mean_lower, unit), change: change(before.mean, after.mean) },
  ];
}

// What's said about the bounds under the table: the level and side, then what SurPyval doesn't give.
export function boundsWords(preview) {
  if (!preview) return [];
  // No bounds at all (a model from parameters): say why, and nothing about their level.
  const none = preview.after?.bounds_note || preview.before?.bounds_note;
  if (none) return [none];
  const held = preview.total_life_scale != null ? "the factor taken as known" : "the hazard ratio held fixed";
  const out = [`Bounds are ${LEVEL_TEXT} one-sided lower bounds, with ${held}.`];
  if (preview.after?.mean_note) out.push(preview.after.mean_note);
  return out;
}

// A time on a model that lasts k times as long as its original, as the original has it: "730.5 days here is
// 91.31 days in “Cassettes at 55 °C”", so a claim at the conditions of use is read as the time to test for.
// null for any other model, a hazard ratio's included (its times aren't the original's stretched).
export function sourceTimeWords(results, t, unit) {
  const a = results?.adjusted;
  const k = a?.total_life_scale != null ? Number(a.life_scale) : NaN;
  if (!(k > 0) || k === 1 || !(Number(t) > 0)) return null;
  const u = unit ? unitInText(unit) : "";
  return `${formatWithUnit(Number(t), u, { sig: 6 })} here is ${formatWithUnit(Number(t) / k, u, { sig: 4 })} in “${a.from_name || "the original"}”.`;
}

// The model page's line for a model adjusted from another: its original, and what was done to it
// ("1.5 times its hazard at every age" or "lasts 8 times as long"), with where the factor comes from.
export function adjustedLine(results) {
  const a = results?.adjusted;
  if (!a) return null;
  // A model saved as a life scale before Dec 2026 is a hazard ratio (it has no total_life_scale).
  const how = a.life_scale != null && a.total_life_scale != null
    ? `lasts ${fmt(a.life_scale)} times as long` : `${fmt(a.hazard_ratio)} times its hazard at every age`;
  return { from: a.from_model_id, name: a.from_name || "another model", how, reason: a.reason || null };
}
