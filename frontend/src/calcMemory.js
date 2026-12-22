// The question last asked in a saved model's Calculator (the time, the age, the function), kept in this
// browser so the page opens on it again (persona runs, Dec 2026: an answer quoted to someone at 2,000
// hours read 2,200 the next time the page was opened). Never sent anywhere; the newest 50 models.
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
