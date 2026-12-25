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

// Fit an item where the position has positions inside it: the item goes in at this position itself,
// and a part inside (an impeller in a pump) is fitted at its own position (a pump's Fit an item was
// taken for its impeller's). "" otherwise.
export function fitInsideNote(position) {
  const kids = (position?.children || []).map((c) => c?.name).filter(Boolean);
  if (!kids.length) return "";
  const named = kids.length > 3 ? `${kids.slice(0, 3).join(", ")} and ${kids.length - 3} more` : kids.join(", ");
  return `This fits the item at ${position.name} itself. A part inside it (${named}) is fitted at its own position: open that position and fit it there.`;
}
