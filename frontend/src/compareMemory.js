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

// The same settings in the page's address, so a link to a comparison (attached to a failure report, sent to a
// colleague) opens on it for anyone who can open the data, and not on an empty form:
// ?compare=<group column>&run=1&time=<column>&status=<column>&… A setting not in it is empty.
const IN_ADDRESS = { timeCol: "time", endCol: "until", censorCol: "status", causeCol: "mode", entryCol: "from", countCol: "count",
  unit: "unit", tau: "window", reference: "against" };
export const COMPARE_PARAMS = ["compare", "run", ...Object.values(IN_ADDRESS), "read"];

// The address's params for these settings: { compare, run, time, … }, null for one it leaves out.
export function compareParams(asked) {
  const out = { compare: asked.groupCol, run: "1" };
  for (const [k, name] of Object.entries(IN_ADDRESS)) out[name] = asked[k] == null || asked[k] === "" ? null : String(asked[k]);
  const read = asked.censorCol && asked.status ? { ...(asked.status.c_invert ? { invert: true } : {}), ...(asked.status.c_map ? { map: asked.status.c_map } : {}) } : {};
  out.read = Object.keys(read).length ? JSON.stringify(read) : null;
  return out;
}

// The settings an address asks for, or null: it names no time column (an older or shorter link, which starts
// from the data's own reading), or a column the data doesn't have.
export function askedCompare(query, columns) {
  const q = new URLSearchParams(query || "");
  if (!q.get("compare") || !q.get("time")) return null;
  const out = { groupCol: q.get("compare"), reference: null, status: { c_invert: false, c_map: null } };
  for (const [k, name] of Object.entries(IN_ADDRESS)) out[k] = q.get(name) ?? (k === "reference" ? null : "");
  try {
    const read = JSON.parse(q.get("read") || "{}");
    out.status = { c_invert: read?.invert === true, c_map: read?.map && typeof read.map === "object" ? read.map : null };
  } catch { return null; }
  const names = new Set((columns || []).map((c) => c.name));
  return COLUMNS.every((k) => !out[k] || names.has(out[k])) ? out : null;
}
