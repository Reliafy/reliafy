import { useEffect, useRef, useState } from "react";
import { toastClass, toastDelay, toastDismissible, toastRole } from "./toast.js";
import "./Toast.css";

// The one toast: a short message that something happened, with at most one
// action (Undo, Open). Guideline: docs/design-system/components/Toast.md.
//
//   message    what happened, past tense ("Deleted Pump 3."); empty = nothing shown
//   action     optional {label, onSelect, busy, busyLabel, title, disabled}
//   onClose    called on ✕ and when `duration` runs out
//   duration   ms before it goes by itself (restarts when the message changes,
//              paused while hovered or focused); null = stays until dismissed
//   tone       "danger" for a failed action (role="alert")
//   placement  "screen" (fixed at the bottom centre; the default), "inline"
//              (a box in the flow of a pane) or "toolbar" (a bold line in a
//              toolbar's gap, no box and no ✕; RbdToolbar.md)
//   live       false when the page announces it through its own live region
//
// One at a time: a page keeps one toast in state and replaces it. Give it a
// `key` that changes with each new toast when the same words can come twice.
export default function Toast({
  message, action = null, onClose, duration = 8000, tone = null,
  placement = "screen", live = true, className = "",
}) {
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const close = useRef(onClose);
  close.current = onClose;
  const delay = toastDelay({ duration, message, held: hovered || focused });
  useEffect(() => {
    if (delay == null) return undefined;
    const t = setTimeout(() => close.current?.(), delay);
    return () => clearTimeout(t);
  }, [delay, message]);
  const busy = !!action?.busy;
  return (
    <div className={toastClass({ placement, tone, message, className })}
         role={toastRole({ tone, live })}
         title={placement === "toolbar" && message ? String(message) : undefined}
         onMouseEnter={() => setHovered(true)} onMouseLeave={() => setHovered(false)}
         onFocus={() => setFocused(true)}
         onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setFocused(false); }}>
      {message && (placement === "toolbar" ? message : <span className="toast-msg">{message}</span>)}
      {message && action && (
        <button type="button" className="secondary sm" onClick={action.onSelect}
                disabled={busy || action.disabled} title={action.title}>
          {busy ? (action.busyLabel || `${action.label}…`) : action.label}
        </button>
      )}
      {message && toastDismissible({ placement, onClose }) && (
        <button type="button" className="toast-x" onClick={onClose} aria-label="Dismiss">✕</button>
      )}
    </div>
  );
}
