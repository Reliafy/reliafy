// How a dataset's groups were last compared (Compare groups), kept for this browser tab so that Back,
// or opening it again, shows the comparison and not an empty form. Only the settings are kept: the
// answer is worked out afresh from the data. Never sent anywhere; the newest 20 datasets.
const KEY = "reliafy.compare.asked";
const MOST = 20;
const COLUMNS = ["timeCol", "endCol", "groupCol", "censorCol", "causeCol", "entryCol", "countCol"];

const tab = () => { try { return globalThis.sessionStorage || null; } catch { return null; } };
const read = (store) => {
  try {
    const all = JSON.parse(store.getItem(KEY) || "[]");
    return Array.isArray(all) ? all : [];
  } catch { return []; }
};

// ``asked``: { timeCol, endCol, groupCol, censorCol, causeCol, entryCol, countCol, status, unit, tau, reference }.
export function keepCompare(datasetId, asked, store = tab()) {
  if (!datasetId || !store) return;
  const id = String(datasetId);
  const next = [{ ...asked, id }, ...read(store).filter((e) => e?.id !== id)].slice(0, MOST);
  try { store.setItem(KEY, JSON.stringify(next)); } catch { /* a private window: not kept */ }
}

// The settings last compared with, or null: none kept, a column since gone, or a link that asks for a
// split by another column (``splitBy``).
export function lastCompare(datasetId, columns, splitBy = null, store = tab()) {
  if (!datasetId || !store) return null;
  const hit = read(store).find((e) => e?.id === String(datasetId));
  if (!hit || !hit.timeCol || !hit.groupCol || (splitBy && splitBy !== hit.groupCol)) return null;
  const names = new Set((columns || []).map((c) => c.name));
  return COLUMNS.every((k) => !hit[k] || names.has(hit[k])) ? hit : null;
}
