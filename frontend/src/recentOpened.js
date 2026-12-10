// Maintenance packages a user opened lately, remembered on this device per
// workspace, for Home's Recent (beside what they changed, which the server
// reads from the event log). Storage can throw (private mode, blocked site
// data), so every read and write is guarded: Recent still shows what they
// changed without it.
const KEY = (ws) => `reliafy.recentOpened.${ws || "personal"}`;
export const OPENED_KEPT = 8;

export function openedRecently(ws, storage = globalThis.localStorage) {
  try {
    const raw = storage?.getItem(KEY(ws));
    const v = raw ? JSON.parse(raw) : [];
    return Array.isArray(v) ? v.filter((r) => r && r.kind && r.id && r.name && r.path) : [];
  } catch {
    return [];
  }
}

// Note that `item` ({kind, id, name, path, detail}) was opened `at` (ISO).
export function noteOpened(ws, item, at = new Date().toISOString(), storage = globalThis.localStorage) {
  if (!item?.id || !item?.kind) return;
  try {
    const rest = openedRecently(ws, storage).filter((r) => !(r.kind === item.kind && r.id === item.id));
    const row = { kind: item.kind, id: item.id, name: item.name, path: item.path, detail: item.detail || null, at };
    storage?.setItem(KEY(ws), JSON.stringify([row, ...rest].slice(0, OPENED_KEPT)));
  } catch {
    // Not remembered on this device.
  }
}
