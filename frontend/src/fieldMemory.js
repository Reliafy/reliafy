// The field failures last set beside a prediction (Against the field), kept for this browser tab so that coming
// back through the menu shows the comparison and not empty boxes, as Compare groups does (compareMemory.js).
// Never sent anywhere; the newest 20 predictions.
const KEY = "reliafy.prediction.field";
const MOST = 20;

const tab = () => { try { return globalThis.sessionStorage || null; } catch { return null; } };
const read = (store) => {
  try {
    const all = JSON.parse(store.getItem(KEY) || "[]");
    return Array.isArray(all) ? all : [];
  } catch { return []; }
};

// ``asked``: { failures, hours }, both as text.
export function keepField(predictionId, asked, store = tab()) {
  if (!predictionId || !store) return;
  const id = String(predictionId);
  const next = [{ id, failures: asked.failures, hours: asked.hours }, ...read(store).filter((e) => e?.id !== id)].slice(0, MOST);
  try { store.setItem(KEY, JSON.stringify(next)); } catch { /* a private window: not kept */ }
}

export function lastField(predictionId, store = tab()) {
  if (!predictionId || !store) return null;
  const hit = read(store).find((e) => e?.id === String(predictionId));
  return hit?.failures && hit?.hours ? { failures: hit.failures, hours: hit.hours } : null;
}
