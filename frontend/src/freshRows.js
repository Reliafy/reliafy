// Positions just added (New position inside, Add several…), newest last, so the Explorer's tree can
// mark the new rows and ask whether a look-alike backs up its sibling (treeAsk.js). Kept in memory
// for the session only; forms elsewhere on the page (AddSeveral in the Summary panel) say what
// they made through here, without being handed a callback.
const fresh = [];
const listeners = new Set();
const MAX = 200;

export function markFresh(ids) {
  for (const id of ids || []) {
    if (!id) continue;
    const at = fresh.indexOf(id);
    if (at >= 0) fresh.splice(at, 1);
    fresh.push(id);
  }
  if (fresh.length > MAX) fresh.splice(0, fresh.length - MAX);
  for (const l of listeners) l([...fresh]);
}

export function forgetFresh(ids) {
  for (const id of ids || []) {
    const at = fresh.indexOf(id);
    if (at >= 0) fresh.splice(at, 1);
  }
  for (const l of listeners) l([...fresh]);
}

export const freshNow = () => [...fresh];

// listener(ids) on every change; returns the unsubscribe.
export function onFresh(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
