import { useEffect, useLayoutEffect, useRef, useState } from "react";

// How many of a one-line breadcrumb's upper steps to fold behind "…" (Breadcrumbs fit="fold"), so the
// ones left keep their whole names: measured, one more folded each pass until it fits or only the
// nearest is left. `path`: what's drawn (a new one starts again); `count`: its steps; `off`: every step
// on show, nothing folded. `ref` goes on the breadcrumb. A new width starts again too: the width of the
// box around it, as its own changes when it folds.
const NEAREST = 100; // px the nearest step keeps, or its whole name, before another one folds
const tight = (nav) => {
  const last = nav.querySelector("li:last-child > :last-child");
  return nav.scrollWidth > nav.clientWidth + 1 || (!!last && last.scrollWidth > last.clientWidth + 1 && last.clientWidth < NEAREST);
};

export default function useFoldedCrumbs(path, count, off = false) {
  const [el, ref] = useState(null);
  const [fold, setFold] = useState({ skip: 0 }); // an object: starting again measures again, even from 0
  const { skip } = fold;
  const at = useRef({ path: null, width: 0 });
  useLayoutEffect(() => {
    if (!el?.isConnected) return; // just taken away: the row picked has nothing above it
    if (at.current.path !== path) {
      at.current = { path, width: el.parentElement.clientWidth };
      if (skip) { setFold({ skip: 0 }); return; }
    }
    if (!off && skip < count - 1 && tight(el)) setFold({ skip: skip + 1 });
  }, [el, fold, skip, off, count, path]);
  useEffect(() => {
    const box = el?.parentElement;
    if (!box || typeof ResizeObserver !== "function") return undefined;
    const ro = new ResizeObserver(() => {
      if (box.clientWidth !== at.current.width) { at.current.width = box.clientWidth; setFold({ skip: 0 }); }
    });
    ro.observe(box);
    return () => ro.disconnect();
  }, [el]);
  return { ref, skip };
}
