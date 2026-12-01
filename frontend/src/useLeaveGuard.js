import { useEffect, useRef } from "react";
import { useNavigate } from "react-router-dom";

// Asks before leaving with changes not yet kept: a click on a link to another page (the menu, a
// breadcrumb, a link in the text) and closing or reloading the tab. `isDirty()` is read at the
// moment (a ref's current); `ask()` resolves true to leave (the app's confirm dialog). The app runs
// on a plain BrowserRouter, which has no route blocker, so links are caught as they're clicked.
export function useLeaveGuard(isDirty, ask) {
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
      if (!leavesPage(url, window.location)) return;
      e.preventDefault();
      e.stopPropagation();
      Promise.resolve(latest.current.ask()).then((ok) => {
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

// Whether a link goes to another page of the app (another origin isn't ours to hold; the same page
// with another query is the page's own business: its rows and tabs ask for themselves).
export function leavesPage(url, here) {
  return url.origin === here.origin && url.pathname !== here.pathname;
}
