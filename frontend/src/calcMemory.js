// The question last asked in a saved model's Calculator (the time, the age, the function), kept in this
// browser so the page opens on it again (persona runs, Dec 2026: an answer quoted to someone at 2,000
// hours read 2,200 the next time the page was opened). Never sent anywhere; the newest 50 models.
import { checkTime } from "./lifeResults.js";

const KEY = "reliafy.calc.asked";
const MOST = 50;
const FIELDS = ["mode", "active", "t", "condAge", "rTarget"];

const read = (store) => {
  try {
    const all = JSON.parse(store.getItem(KEY) || "[]");
    return Array.isArray(all) ? all : [];
  } catch { return []; }
};
const local = () => { try { return globalThis.localStorage || null; } catch { return null; } };

// The question asked of a fit not saved yet: kept with the model once it's saved (keepHeld).
let held = null;
export function keepHeld(modelId, store = local()) {
  const h = held;
  held = null;
  if (modelId && h) keepAsked(modelId, h.unit, h.state, h.start, store);
}

// What was asked of this model, as fields for the calculator's state; {} when nothing was, or the
// model's unit has changed since (2,000 hours isn't 2,000 days).
export function askedOf(modelId, unit = "", store = local()) {
  if (!modelId || !store) return {};
  const hit = read(store).find((e) => e?.id === String(modelId) && e.unit === String(unit || ""));
  return hit ? Object.fromEntries(FIELDS.filter((f) => hit[f] != null).map((f) => [f, hit[f]])) : {};
}

// The question as Download as Python takes it (?at=, ?age=): a function of time asked at a time, or a
// unit's remaining life at its age. {} for a time at a reliability, whose B-lives the script always prints.
// Correlated lives keep a time per life and no mode: ?times=4000,3000.
export function askedTimes(modelId, unit = "", store = local()) {
  const asked = askedOf(modelId, unit, store);
  const read = (text, options) => { const c = checkTime(text, { unit, ...options }); return c.ok && c.value > 0 ? c.value : null; };
  if (!asked.mode) return asked.t && /^[\d.,e+-]+$/.test(asked.t) ? { times: asked.t } : {};
  if (asked.mode === "time") return {};
  const age = read(asked.condAge ?? "", { optional: true });
  const at = asked.mode === "remaining" ? null : read(asked.t ?? "", {});
  return { ...(at ? { at } : {}), ...(age ? { age } : {}) };
}

// Keep ``state``'s question, or forget it when it's the one the page starts on (``start``).
export function keepAsked(modelId, unit, state, start = {}, store = local()) {
  if (!modelId) held = state ? { unit, state: { ...state }, start: { ...start } } : null;
  if (!modelId || !store || !state) return;
  const id = String(modelId);
  const rest = read(store).filter((e) => e?.id !== id);
  const same = FIELDS.every((f) => String(state[f] ?? "") === String(start[f] ?? ""));
  const next = same ? rest : [{ id, unit: String(unit || ""), ...Object.fromEntries(FIELDS.map((f) => [f, state[f]])) }, ...rest];
  try { store.setItem(KEY, JSON.stringify(next.slice(0, MOST))); } catch { /* a private window: not kept */ }
}

// A copy opens on the question its original was last asked (a diagram's copy came back on Long run after
// a year was asked for).
export function copyAsked(fromId, toId, store = local()) {
  if (!fromId || !toId || !store) return;
  const all = read(store);
  const hit = all.find((e) => e?.id === String(fromId));
  if (!hit) return;
  const next = [{ ...hit, id: String(toId) }, ...all.filter((e) => e?.id !== String(toId))];
  try { store.setItem(KEY, JSON.stringify(next.slice(0, MOST))); } catch { /* a private window: not kept */ }
}
