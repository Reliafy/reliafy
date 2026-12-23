// What was last typed in a tool, kept for this browser tab so that Back, a reload or another tab of the
// page doesn't empty the form (persona runs, Dec 2026). ``key`` names the tool and what it's for
// ("overhaul:<model id>"); ``value`` is a plain object. Never sent anywhere; the newest 30.
const KEY = "reliafy.tools.typed";
const MOST = 30;

const tab = () => { try { return globalThis.sessionStorage || null; } catch { return null; } };
const read = (store) => {
  try {
    const all = JSON.parse(store.getItem(KEY) || "[]");
    return Array.isArray(all) ? all : [];
  } catch { return []; }
};

export function keepTyped(key, value, store = tab()) {
  if (!key || !store) return;
  const next = [{ key, value }, ...read(store).filter((e) => e?.key !== key)].slice(0, MOST);
  try { store.setItem(KEY, JSON.stringify(next)); } catch { /* a private window: not kept */ }
}

// {} when nothing was kept.
export function lastTyped(key, store = tab()) {
  if (!key || !store) return {};
  const v = read(store).find((e) => e?.key === key)?.value;
  return v && typeof v === "object" && !Array.isArray(v) ? v : {};
}
