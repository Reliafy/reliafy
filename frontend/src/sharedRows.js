import { formatCount } from "./format.js";
import { formatDate } from "./dates.js";
import { lastEditedText } from "./rbdSaveState.js";

// A shared dataset's table heading (/p/:token): every row when the page carries them all, else how many
// of how many it shows (EDU-J04: "first 8 rows" read as if that was the whole exercise).
export function sharedRowsHeading(shown, total, noun = "rows") {
  const n = Number(shown) || 0;
  const all = Number.isFinite(Number(total)) && total != null ? Number(total) : n;
  const one = noun.replace(/s$/, "");
  if (n >= all) return `${formatCount(all)} ${all === 1 ? one : noun}`;
  return `First ${formatCount(n)} of ${formatCount(all)} ${noun} shown`;
}

// When a shared model's figures last changed: a public link shows the model as it is now, so a refit after
// the link was sent changes what the page says. "Figures last changed 22 Dec 2026"; for a model saved before
// that date was kept, "Saved 3 Nov 2026". A diagram says when it was last edited, to the minute: a report's
// own date doesn't move when a diagram in it does. null for anything else.
const MODEL_KINDS = new Set(["models", "recurrent_models", "degradation_models"]);
export function figuresDateText(collection, artifact) {
  if (collection === "rbds") return lastEditedText(artifact?.edited_at) || null;
  if (!MODEL_KINDS.has(collection) || !artifact) return null;
  const changed = formatDate(artifact.figures_changed_at);
  if (changed) return `Figures last changed ${changed}`;
  const saved = formatDate(artifact.created_at);
  return saved ? `Saved ${saved}` : null;
}

// A share link's expiry, as the page says it (CMA-J07: a client couldn't tell when the link stops
// working): "Link expires on 13 Dec 2026", or null for a link that doesn't expire.
export function shareExpiryText(iso) {
  if (!iso) return null;
  const when = formatDate(iso);
  return when ? `Link expires on ${when}` : null;
}
