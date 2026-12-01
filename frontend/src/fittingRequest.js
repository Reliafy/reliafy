// Replace…, Remove… or Fit an item… asked for from a position's row menu (#989): the Summary panel
// opens that form under the position's facts. The menu and the panel are far apart in the page, so
// the ask is held here until the panel for that position takes it.
const pending = new Map();
const listeners = new Set();

export function requestFitting(positionId, kind) {
  pending.set(positionId, kind);
  for (const fn of listeners) fn(positionId);
}
// The kind asked for this position (once), or null.
export function takeFitting(positionId) {
  const kind = pending.get(positionId) || null;
  pending.delete(positionId);
  return kind;
}
export function onFitting(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
