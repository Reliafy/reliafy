import { useEffect, useRef } from "react";

// An answer that lands under its form in a panel that scrolls inside itself (a model's Plan ahead):
// brought into view when it arrives, so half of it isn't left below an edge that doesn't look like it
// scrolls. Put the ref on the answer's box; nothing moves when it already fits.
export default function useShowAnswer(answer) {
  const ref = useRef(null);
  useEffect(() => {
    if (answer) ref.current?.scrollIntoView?.({ block: "nearest" });
  }, [answer]);
  return ref;
}
