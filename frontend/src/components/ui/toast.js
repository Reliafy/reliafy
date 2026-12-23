// The Toast's rules, kept apart from React so they can be tested
// (Toast.jsx draws it; guideline docs/design-system/components/Toast.md).

export const TOAST_PLACEMENTS = ["screen", "inline", "toolbar"];

// What a screen reader is told: a failed action interrupts, anything else
// waits its turn. `live: false` when the page already announces it itself.
export function toastRole({ tone, live = true } = {}) {
  if (!live) return undefined;
  return tone === "danger" ? "alert" : "status";
}

// How long it shows before it goes by itself: `duration` ms, never while the
// pointer or the keyboard is on it, and never when there's nothing to say.
// null (or 0) means it stays until dismissed.
export function toastDelay({ duration, message, held = false } = {}) {
  if (!message || held) return null;
  return Number.isFinite(duration) && duration > 0 ? duration : null;
}

// A toolbar's gap holds about this many letters on its two lines. A longer message floats under the
// row, whole ("Added Pump 4 after Pump 3, in series. For one beside it instead: …" lost its second half).
const TOOLBAR_GAP = 60;
export const toolbarLong = (message) => String(message || "").length > TOOLBAR_GAP;
// How long a message takes to read: about 60 ms a letter, from `least` up to 10 s.
export const readingTime = (message, least = 2600) => Math.min(10000, Math.max(least, 60 * String(message || "").length));

// The ✕ shows on a box (screen, inline); a toolbar line goes by itself.
export function toastDismissible({ placement = "screen", onClose } = {}) {
  return placement !== "toolbar" && typeof onClose === "function";
}

export function toastClass({ placement = "screen", tone, message, className = "" } = {}) {
  const where = TOAST_PLACEMENTS.includes(placement) ? placement : "screen";
  return ["toast", `toast-${where}`, tone === "danger" && "is-danger", where === "toolbar" && toolbarLong(message) && "is-long", !message && "is-empty", className]
    .filter(Boolean).join(" ");
}
