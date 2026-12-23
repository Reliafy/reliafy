import { useEffect, useRef } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { backGuard } from "./backGuard.js";

// Asks before leaving with changes not yet kept: a click on a link to another page (the menu, a
// breadcrumb, a link in the text), the browser's Back and Forward (a swipe on a phone), and closing
// or reloading the tab. `isDirty()` is read at the
// moment (a ref's current); `ask()` resolves true to leave (the app's confirm dialog). The app runs
// on a plain BrowserRouter, which has no route blocker, so links are caught as they're clicked.
export function useLeaveGuard(isDirty, ask) {
  useBackGuard(isDirty, ask);
  useLinkGuard(isDirty, ask);
}

// Links and closing the tab, without Back.
function useLinkGuard(isDirty, ask) {
  const navigate = useNavigate();
  const latest = useRef({ isDirty, ask });
  latest.current = { isDirty, ask };
  useEffect(() => {
    const onClick = (e) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      if (!latest.current.isDirty()) return;
      const a = e.target?.closest?.("a[href]");
      if (!a || (a.target && a.target !== "_self") || a.hasAttribute("download")) return;
      const url = new URL(a.href, window.location.href);
      if (!leavesPage(url, window.location) || opensBeside(a, e)) return;
      e.preventDefault();
      e.stopPropagation();
      askOnce(latest.current.ask).then((ok) => {
        if (ok) navigate(url.pathname + url.search + url.hash);
      });
    };
    const onUnload = (e) => {
      if (!latest.current.isDirty()) return;
      e.preventDefault();
      e.returnValue = "";
    };
    document.addEventListener("click", onClick, true);
    window.addEventListener("beforeunload", onUnload);
    return () => {
      document.removeEventListener("click", onClick, true);
      window.removeEventListener("beforeunload", onUnload);
    };
  }, [navigate]);
}

// A link a person reads and comes back from (the plans, their datasets, from a form that's half
// filled in: `data-new-tab`) opens beside the page, so what's typed stays and nothing is asked.
export function opensBeside(a, e, win = globalThis.window) {
  if (a.dataset?.newTab == null) return false;
  e.preventDefault();
  e.stopPropagation();
  win.open(a.href, "_blank", "noopener");
  return true;
}

// The question, once: Back pressed while it's up for a link or an Escape doesn't ask it again.
export const askOnce = (ask) => (backGuard ? backGuard.question(ask) : Promise.resolve(ask()));

// Asks what every page and dialog open now would ask, before something that takes them all down
// (changing workspace). Resolves true to go ahead.
export const askToLeave = () => (backGuard ? backGuard.leave() : Promise.resolve(true));

// useLeaveGuard for a pane beside a page (Edit fit). On a phone the pane is the whole screen, so the
// phone's Back closes it, as ‹ Back does, and the page under it stays; `close()` is the pane's own
// close, which asks first when something would be lost.
export function usePaneGuard({ isDirty, ask, close, phone = false }) {
  useBackGuard(() => phone || isDirty(), phone ? async () => { await close(); return false; } : ask, () => phone);
  useLinkGuard(isDirty, ask);
}

// Back and Forward alone, for a page that holds its links itself (the RBD editor).
export function useBackGuard(isDirty, ask, anyMove = null) {
  const location = useLocation();
  const latest = useRef({ isDirty, ask, anyMove });
  latest.current = { isDirty, ask, anyMove };
  const at = useRef({ pathname: location.pathname });
  useEffect(() => { at.current = { pathname: window.location.pathname, idx: window.history.state?.idx }; }, [location]);
  useEffect(() => backGuard?.hold({
    at: () => at.current, isDirty: () => latest.current.isDirty(), ask: () => latest.current.ask(),
    anyMove: () => !!latest.current.anyMove?.(),
  }), []);
}

// useLeaveGuard for a dialog: asks once anything has been typed or changed inside the element
// `selector` names (an input or change event there), as a form keeps its values in many children.
// Returns the ref, so a save can clear it (`typed.current = false`).
export function useTypedLeaveGuard(selector, ask) {
  const typed = useRef(false);
  useEffect(() => {
    const on = (e) => { if (e.target?.closest?.(selector)) typed.current = true; };
    document.addEventListener("input", on, true);
    document.addEventListener("change", on, true);
    return () => {
      document.removeEventListener("input", on, true);
      document.removeEventListener("change", on, true);
    };
  }, [selector]);
  useLeaveGuard(() => typed.current, ask);
  return typed;
}

// A dialog's own close (Escape, Cancel, ×, the overlay) with the same guard: nothing typed, it closes
// at once; something typed, `ask()` first, and it closes only on a yes. `typed` is the ref
// useTypedLeaveGuard returns (DES-J10: Escape on the block dialog threw the edits away unasked).
export function guardedClose(typed, ask, close) {
  return async () => {
    if (typed?.current && !(await askOnce(ask))) return;
    close?.();
  };
}

// Whether a link goes to another page of the app (another origin isn't ours to hold; the same page
// with another query is the page's own business: its rows and tabs ask for themselves).
export function leavesPage(url, here) {
  return url.origin === here.origin && url.pathname !== here.pathname;
}
