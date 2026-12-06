import { formatCount } from "./format.js";

// A shared dataset's table heading (/p/:token): every row when the page carries them all, else how many
// of how many it shows (EDU-J04: "first 8 rows" read as if that was the whole exercise).
export function sharedRowsHeading(shown, total, noun = "rows") {
  const n = Number(shown) || 0;
  const all = Number.isFinite(Number(total)) && total != null ? Number(total) : n;
  const one = noun.replace(/s$/, "");
  if (n >= all) return `${formatCount(all)} ${all === 1 ? one : noun}`;
  return `First ${formatCount(n)} of ${formatCount(all)} ${noun} shown`;
}
