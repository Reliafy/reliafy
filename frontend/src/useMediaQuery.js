import { useEffect, useState } from "react";

// Calls `onChange(matches)` each time the window starts or stops matching
// `query`; returns the function that stops listening.
export function watchMedia(query, onChange) {
  const mq = window.matchMedia(query);
  const listener = () => onChange(mq.matches);
  mq.addEventListener("change", listener);
  return () => mq.removeEventListener("change", listener);
}

// True while the window matches `query`, following it as it changes. The first
// render already has the answer, read from the window (a browser-only hook:
// it needs `window.matchMedia`).
export default function useMediaQuery(query) {
  const [on, setOn] = useState(() => window.matchMedia(query).matches);
  useEffect(() => watchMedia(query, setOn), [query]);
  return on;
}
