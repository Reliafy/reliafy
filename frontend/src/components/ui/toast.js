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

// The ✕ shows on a box (screen, inline); a toolbar line goes by itself.
export function toastDismissible({ placement = "screen", onClose } = {}) {
  return placement !== "toolbar" && typeof onClose === "function";
}

export function toastClass({ placement = "screen", tone, message, className = "" } = {}) {
  const where = TOAST_PLACEMENTS.includes(placement) ? placement : "screen";
  return ["toast", `toast-${where}`, tone === "danger" && "is-danger", !message && "is-empty", className]
    .filter(Boolean).join(" ");
}
