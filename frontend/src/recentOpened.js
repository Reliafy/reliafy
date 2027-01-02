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

// ---- The records opened lately ---------------------------------------------
// Every record's page names itself (components/usePageTitle.js), so what a user last opened is
// known here: for Home's Recent and for the search box before anything is typed. On this device
// only, per workspace, forgotten when a record is deleted and at sign-out.
const PAGES = "reliafy.recentPages.";
export const PAGES_KEPT = 20;
// A record's address ends in its id: digits in it, or a sample's ("sample-model-…").
const RECORD = /\/(sample-[^/]+|[^/]*\d[^/]*)$/;

export function pagesOpened(ws, storage = globalThis.localStorage) {
  try {
    const v = JSON.parse(storage?.getItem(PAGES + (ws || "personal")) || "[]");
    return Array.isArray(v) ? v.filter((r) => r && r.path && r.name) : [];
  } catch {
    return [];
  }
}

const keep = (key, rows, storage) => {
  try {
    storage?.setItem(key, JSON.stringify(rows.slice(0, PAGES_KEPT)));
  } catch {
    // Not remembered on this device.
  }
};

export function notePage(ws, path, name, at = new Date().toISOString(), storage = globalThis.localStorage) {
  if (!name || !RECORD.test(path || "")) return;
  keep(PAGES + (ws || "personal"), [{ path, name: String(name), at }, ...pagesOpened(ws, storage).filter((r) => r.path !== path)], storage);
}

// A record deleted (the API address it was deleted at ends in its id).
export function forgetRecord(ws, url, storage = globalThis.localStorage) {
  const id = String(url || "").split("?")[0].split("/").pop();
  const rows = pagesOpened(ws, storage);
  const left = rows.filter((r) => r.path.split("/").pop() !== id);
  if (id && left.length < rows.length) keep(PAGES + (ws || "personal"), left, storage);
}

// Signed out: the next person at this device doesn't see what was opened.
export function forgetPages(storage = globalThis.localStorage) {
  try {
    for (const k of Object.keys(storage || {})) if (k.startsWith(PAGES)) storage.removeItem(k);
  } catch {
    // Nothing to forget.
  }
}
