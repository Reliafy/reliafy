import { formatCount } from "./format.js";
import { formatDate } from "./dates.js";

// A shared dataset's table heading (/p/:token): every row when the page carries them all, else how many
// of how many it shows (EDU-J04: "first 8 rows" read as if that was the whole exercise).
export function sharedRowsHeading(shown, total, noun = "rows") {
  const n = Number(shown) || 0;
  const all = Number.isFinite(Number(total)) && total != null ? Number(total) : n;
  const one = noun.replace(/s$/, "");
  if (n >= all) return `${formatCount(all)} ${all === 1 ? one : noun}`;
  return `First ${formatCount(n)} of ${formatCount(all)} ${noun} shown`;
}

// A share link's expiry, as the page says it (CMA-J07: a client couldn't tell when the link stops
// working): "Link expires on 13 Dec 2026", or null for a link that doesn't expire.
export function shareExpiryText(iso) {
  if (!iso) return null;
  const when = formatDate(iso);
  return when ? `Link expires on ${when}` : null;
}
