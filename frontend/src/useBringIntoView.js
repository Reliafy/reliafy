import { useEffect, useRef } from "react";

// A form opened in a panel by a button somewhere else (Add several… beside the tree, Add a counter…):
// brought into view and its first field focused when it opens, so the click visibly does something
// even when the form lands below the fold (planning #1013: "Add several…" read as no response).
// Put the ref on an element wrapping the form.
export function useBringIntoView() {
  const ref = useRef(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
    el.querySelector("input:not([type=hidden]):not([disabled]), select, textarea")?.focus({ preventScroll: true });
  }, []);
  return ref;
}
