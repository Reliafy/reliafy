// A dropdown on the RBD toolbar, and the hook that keeps an open popover inside the window.
import { useCallback, useLayoutEffect, useRef, useState } from "react";
import useMenuDismiss from "../../../components/useMenuDismiss.js";
import { Caret } from "./icons.jsx";

// A toolbar dropdown (#314): the trigger, and a menu of .ovm-item buttons that
// closes like every menu (useMenuDismiss) or on choosing an item. Items stay mounted.
// ``look``: the trigger's button classes ("secondary sm", or "sm" for the primary, "ghost sm").
// ``blockedBy``: greyed; the id of the line on the page that says why.
export default function ToolbarMenu({ label, title, aria, caret = true, className = "", wt, look = "secondary sm", triggerRef, blockedBy = null, children }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  const close = useCallback(() => setOpen(false), []);
  useMenuDismiss(open, close, ref);
  return (
    <div className={"ovm rbd-tb-menu " + className} ref={ref} data-wt={wt}>
      <button
        ref={triggerRef}
        type="button"
        className={look + " rbd-tb-trigger"}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={aria}
        aria-describedby={blockedBy || undefined}
        disabled={!!blockedBy}
        title={title}
        onClick={() => setOpen((o) => !o)}
      >
        {label}{caret && <span className="rbd-tb-caret"><Caret /></span>}
      </button>
      <div
        className="ovm-menu"
        hidden={!open}
        onClick={(e) => { if (e.target.closest(".ovm-item")) setOpen(false); }}
      >
        {children}
      </div>
    </div>
  );
}

// Keep an open popover inside the window (a phone's toolbar wraps, so a trigger can sit
// anywhere along the row).
export function useKeepOnScreen(open, popRef) {
  useLayoutEffect(() => {
    const el = popRef.current;
    if (!open || !el) return;
    el.style.transform = "";
    const { left, right } = el.getBoundingClientRect();
    const gap = 12;
    const shift = left < gap ? gap - left : right > window.innerWidth - gap ? window.innerWidth - gap - right : 0;
    if (shift) el.style.transform = `translateX(${Math.round(shift)}px)`;
  }, [open, popRef]);
}
