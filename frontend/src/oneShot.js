// One-shot (per-demand) blocks: a device that works or fails each time it is called on (an igniter, a
// squib, a relay). The block's model is { kind: "per_demand", reliability, demands | demand_rate +
// demand_rate_unit, source, modelId?, name?, bound? } (backend/services/rbd_one_shot.py). Tested in
// oneShot.test.js.
import { formatNumber, formatPercentDecimals, roundSig } from "./format.js";
import { typedNumber } from "./typedNumber.js";

export const ONE_SHOT = "per_demand";

export const isOneShot = (model) => model?.kind === ONE_SHOT;

// Every block works or doesn't, however long the mission (one-shot, over a number of demands): no
// time changes the diagram's figures, so none is asked for. A block still to be filled in says nothing
// about time either way.
export function sameAtAnyTime(nodes) {
  const blocks = (nodes || []).filter((n) => !["input", "output", "knode"].includes(n.type) && !n.data?.repeat_of
    && (n.data?.model || n.data?.rbd));
  return blocks.length > 0 && blocks.every((n) => isOneShot(n.data?.model)
    && (n.data.model.demand_rate == null || n.data.model.demand_rate === ""));
}

// A block still to be filled in: no life, and no diagram chosen for a sub-system.
export const isBlank = (n) => !["input", "output", "knode"].includes(n.type) && !n.data?.repeat_of && !n.data?.model && !n.data?.rbd;

// Whether a target for the whole system needs no time beside it. Stricter than sameAtAnyTime: a block with
// no life yet may be given one that depends on the time, and its target is asked for as a mean life over it.
export const needsNoTime = (nodes) => sameAtAnyTime(nodes) && !(nodes || []).some(isBlank);

// The measures a phase counts that a one-shot block can be called on once per ("once per landing").
export const PER_MEASURES = ["Landings", "Starts", "Cycles"];

// The units a demand rate can be per, as the app's unit picker spells them.
export const RATE_UNITS = ["Hours", "Days", "Weeks", "Months", "Years", "Cycles", "Landings", "Starts"];

// "99.95%", "99.95" or "0.9995" → 0.9995: a number above 1 is a percentage. null when not a chance
// above 0 and at most 1 (100%).
export function parseChance(text) {
  const t = String(text ?? "").trim().replace(/%$/, "").trim();
  if (t === "") return null;
  const v = Number(t);
  if (!Number.isFinite(v) || v <= 0) return null;
  const r = String(text).trim().endsWith("%") || v > 1 ? roundSig(v / 100, 12) : v;
  return r > 0 && r <= 1 ? r : null;
}

// A typed percentage said the other way round: a chance of failing of "2" is a chance of working of
// "98%". "" for what isn't a percentage above 0 and below 100.
export function otherChance(text) {
  const v = Number(String(text ?? "").trim().replace(/%$/, "").trim() || NaN);
  return v > 0 && v < 100 ? `${roundSig(100 - v, 12)}%` : "";
}

// The words for a chance: 0.9995 → "99.95%" (up to six decimals, no trailing zeros).
export function chanceText(r) {
  if (r == null || !Number.isFinite(r)) return "";
  return formatPercentDecimals(r, { decimals: 6, trim: true });
}

// A whole number of demands from 0, or null.
export function parseCount(text) {
  const t = String(text ?? "").trim();
  if (t === "") return null;
  const v = typedNumber(t);
  return Number.isInteger(v) && v >= 0 && v <= 10_000_000 ? v : null;
}

// The model for typed settings, or null when they aren't complete. ``how``: "once" | "count" | "rate" |
// "per" (once per landing, start or cycle a mission's phase counts: ``per``). ``fails``: the figure was
// typed as a chance of failing (``chance`` is the other way round by now), so it reopens as one.
export function oneShotModel({ chance, how, count, rate, rateUnit, per, saved = null, fails = false }) {
  const r = saved ? saved.reliability : parseChance(chance);
  if (r == null) return null;
  const base = saved
    ? { kind: ONE_SHOT, source: "saved", modelId: saved.modelId, name: saved.name, reliability: r,
        ...(saved.bound ? { bound: saved.bound } : {}) }
    : { kind: ONE_SHOT, source: "params", reliability: r, ...(fails ? { typed_as: "fails" } : {}) };
  if (how === "count") {
    const n = parseCount(count);
    return n == null ? null : { ...base, demands: n };
  }
  if (how === "per") return per ? { ...base, demands_per: per } : null;
  if (how === "rate") {
    const d = Number(String(rate ?? "").trim());
    if (String(rate ?? "").trim() === "" || !Number.isFinite(d) || d < 0) return null;
    return { ...base, demand_rate: d, demand_rate_unit: rateUnit || "Hours" };
  }
  return base;
}

// How a model is called on: "once" | "count" | "rate" | "per".
export function demandsHow(model) {
  if (model?.demands_per) return "per";
  if (model?.demand_rate != null && model.demand_rate !== "") return "rate";
  if (model?.demands != null && Number(model.demands) !== 1) return "count";
  return "once";
}

const singular = (unit) => String(unit || "").toLowerCase().replace(/s$/, "");

// One line for the block on the canvas and in lists: "One-shot · 99.95% · 40 per day"; "Works 98%" for one
// chance over the whole mission, which is often a part's quoted reliability and no one-shot device.
export function oneShotLine(model) {
  const how = demandsHow(model);
  if (how === "once") return `Works ${chanceText(model.reliability)}`;
  const parts = ["One-shot", chanceText(model.reliability)];
  if (how === "count") parts.push(`${formatNumber(Number(model.demands))} demands`);
  if (how === "rate") parts.push(`${formatNumber(Number(model.demand_rate))} per ${singular(model.demand_rate_unit) || "unit"}`);
  if (how === "per") parts.push(`once per ${singular(model.demands_per)}`);
  return parts.join(" · ");
}

// What the settings come to, under the fields: "Works on all 280 demands: 86.93% (at least one
// miss 13.07%, 0.14 expected)". For a rate, over one of its units.
export function oneShotEcho(model) {
  if (!model || model.reliability == null) return null;
  const r = model.reliability;
  const how = demandsHow(model);
  if (how === "per") {
    return `Works when called on: ${chanceText(r)}. Called on once per ${singular(model.demands_per)}: in a mission, each `
      + `phase's ${String(model.demands_per).toLowerCase()} are its demands (once where nothing counts them).`;
  }
  const n = how === "count" ? Number(model.demands) : how === "rate" ? Number(model.demand_rate) : 1;
  if (n === 1) return `Works when called on: ${chanceText(r)}; fails ${chanceText(1 - r)} of the time.`;
  const all = r ** n;
  const misses = formatNumber(n * (1 - r), { sig: 3 });
  const tail = `${chanceText(roundSig(all, 4))} (at least one miss ${chanceText(roundSig(1 - all, 4))}, `
    + `${misses} expected).`;
  if (how === "rate") return `In one ${singular(model.demand_rate_unit) || "unit"} (${formatNumber(n)} demands), works on all of them: ${tail}`;
  return `Works on all ${formatNumber(n)} demands: ${tail}`;
}

// A saved per-demand fit (a Model document of kind per_demand) as a one-shot reference: its point
// chance and its one-sided lower bound from the test counts.
export function savedOneShot(doc) {
  const pd = doc?.results?.per_demand || {};
  const r = pd.reliability ?? (pd.p != null ? 1 - pd.p : null);
  if (r == null) return null;
  return {
    modelId: doc.id, name: doc.name, reliability: r,
    ...(pd.reliability_lower != null ? { bound: { reliability_lower: pd.reliability_lower,
      confidence: pd.confidence ?? 0.9, demands: pd.demands, failures: pd.failures } } : {}),
  };
}
