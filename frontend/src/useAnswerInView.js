import { useEffect, useRef } from "react";

// An answer that lands under a long form on the page itself (the quick forecasts): when a new one arrives below
// the window's foot, the page moves just far enough to show its figures and chart, so the form just used stays
// in sight where there's room. Nothing moves when they already show. Put the ref on the answer's card.
const SHOW = 460;
export default function useAnswerInView(answer) {
  const ref = useRef(null);
  useEffect(() => {
    const box = answer && ref.current?.getBoundingClientRect?.();
    if (!box) return;
    const below = howFar(box.top, box.height, window.innerHeight);
    if (below > 0) window.scrollBy({ top: below, behavior: "smooth" });
  }, [answer]);
  return ref;
}

// How far to move down for the first SHOW px of a card at `top` to be in a window `inner` px high, never so far
// that its own top goes under the page's bar.
export function howFar(top, height, inner, bar = 76) {
  return Math.max(0, Math.min(top + Math.min(height, SHOW) + 16 - inner, top - bar));
}
