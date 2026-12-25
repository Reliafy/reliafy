import { useCallback, useLayoutEffect, useRef, useState } from "react";
import useMenuDismiss from "./useMenuDismiss.js";

const EDGE = 8; // px kept clear at the screen's right edge

// Compact overflow ("…") menu for a page's secondary actions (share, delete).
// Closes like every menu (useMenuDismiss): outside click, Escape, or the mouse well clear. Children are the menu items (e.g. .ovm-item buttons).
// The items stay mounted while the menu is closed (only hidden), so an item
// that opens a dialog of its own (ShareButton) keeps it open after the click
// that closes the menu. They're ordinary buttons and links reached with Tab, so the button says
// what it opens is expanded and doesn't call it a menu (MoreMenu's, with arrow keys, is one).
//
// With ``label`` it's a menu button instead ("+ New analysis ▾"): a page's
// main action when that action is one of several tools. ``triggerClass``
// replaces the "…" button's look (the Explorer's panel heading draws it as
// the tree pane's 30 × 30 icon buttons); ``disabled`` greys it, with
// ``title`` saying why. ``look="secondary"``: a labelled menu that isn't the page's main action ("Export CSV ▾").
//
// It opens leftwards from the button; where that would run off the screen's left edge (a header's
// actions wrapped to the left of a phone, as on a shared model's page), it opens rightwards, and no further than
// the screen's right edge.
export default function OverflowMenu({ children, label, look = "", ariaLabel, triggerClass = "secondary", disabled = false, title = "More actions" }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  // The focus goes back to the button as the menu closes on it (Escape, or an item chosen): an item is
  // hidden with the menu, and a dialog it opens returns the focus to what had it.
  const trigger = useRef(null);
  const back = () => trigger.current?.focus({ preventScroll: true });
  const close = useCallback(() => {
    if (menu.current?.contains(document.activeElement)) back();
    setOpen(false);
  }, []);
  const menu = useRef(null);
  useMenuDismiss(open, close, ref);
  const [rightwards, setRightwards] = useState(null); // null: leftwards; else where its left edge sits, in px from the button's
  useLayoutEffect(() => {
    const box = open && menu.current?.getBoundingClientRect();
    if (!box) return setRightwards(null);
    if (box.left < 0) setRightwards(Math.min(0, document.documentElement.clientWidth - EDGE - box.width - ref.current.getBoundingClientRect().left));
    return undefined;
  }, [open]);
  return (
    <div className={"ovm" + (rightwards != null ? " is-rightwards" : "")} ref={ref}>
      {label ? (
        <button ref={trigger} type="button" className={`${look ? `${look} ` : ""}ovm-trigger ovm-label`} aria-expanded={open}
                aria-label={ariaLabel} disabled={disabled} onClick={() => setOpen((o) => !o)}>
          {label}
          <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2.2"
               strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>
        </button>
      ) : (
        <button
          ref={trigger}
          type="button"
          className={`${triggerClass} ovm-trigger`}
          aria-label="More actions"
          aria-expanded={open}
          title={title}
          disabled={disabled}
          onClick={() => setOpen((o) => !o)}
        >
          <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor">
            <circle cx="5" cy="12" r="1.8" /><circle cx="12" cy="12" r="1.8" /><circle cx="19" cy="12" r="1.8" />
          </svg>
        </button>
      )}
      <div className="ovm-menu" ref={menu} style={rightwards ? { left: rightwards } : undefined} hidden={!open} onClickCapture={back} onClick={() => setOpen(false)}>
        {children}
      </div>
    </div>
  );
}
