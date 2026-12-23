// The figures of missions flown as today, as they were last worked out in this window. A mission's page
// works its chance out from today's ages each time it's opened, and nothing is kept on the server (the
// ages move every day), so its row in the list had no figure at all. The one just seen is shown there,
// with the time it's from; one not opened yet still says to open it. Gone with the window.
const kept = new Map();
const key = (rbdId, missionId) => `${rbdId}:${missionId}`;
const clock = (at) => `${String(at.getHours()).padStart(2, "0")}:${String(at.getMinutes()).padStart(2, "0")}`;

// `items`: a design's mission, flown by each item built from it: their chances, not the design's own.
export function keepFigure(rbdId, missionId, { chance = null, items = null }, at = new Date()) {
  const chances = (items || []).map((r) => r.chance).filter((v) => v != null);
  if (chance == null && !chances.length) return;
  kept.set(key(rbdId, missionId), { chance, low: chances.length ? Math.min(...chances) : null, high: chances.length ? Math.max(...chances) : null,
    items: chances.length, at });
}

export const dropFigure = (rbdId, missionId) => kept.delete(key(rbdId, missionId));

// {text, title} for a mission's Completes cell, or null when it hasn't been worked out in this window
// today (yesterday's ages aren't today's). `pct` writes a chance.
export function keptFigure(rbdId, missionId, pct, now = new Date()) {
  const f = kept.get(key(rbdId, missionId));
  if (!f || f.at.toDateString() !== now.toDateString()) return null;
  if (f.items) {
    const each = f.items === 1 ? pct(f.low) : `${pct(f.low)} to ${pct(f.high)}`;
    return { text: each, items: f.items, title: `The chance of completing for ${f.items === 1 ? "the item" : `each of the ${f.items} items`} built from it, from ${f.items === 1 ? "its" : "their"} own ages at ${clock(f.at)}` };
  }
  return { text: pct(f.chance), title: `The chance the mission completes, from today's ages at ${clock(f.at)}` };
}
