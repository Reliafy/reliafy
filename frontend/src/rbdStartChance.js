// A repairable block's chance of starting on demand (rbd_start_chance on the server): typed as a
// percentage in the block dialog, stored 0–1 as ``start_chance``, counted once at the window's start.

// The start chance as typed (a percentage) → its error, or null when it's blank or 0–100.
export function startPctError(text) {
  if (text == null || String(text).trim() === "") return null;
  const v = Number(text);
  return Number.isFinite(v) && v >= 0 && v <= 100 ? null : "Enter a percentage from 0 to 100.";
}

// The start chance to store: 0–1, or null (cleared) when blank or 100%.
export function startChanceValue(text) {
  if (text == null || String(text).trim() === "" || startPctError(text)) return null;
  const v = Number(text) / 100;
  return v >= 1 ? null : v;
}
