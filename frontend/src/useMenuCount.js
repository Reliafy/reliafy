import { useCallback, useEffect, useState } from "react";
import { useLocation } from "react-router-dom";

const EVERY_MS = 60_000; // at most this often while moving about the app

// A count the menu shows beside an entry. Read when the workspace opens, when `event` says something here changed
// it, and as they move about the app, at most once a minute.
//   of     the workspace it's counted for; null where there's nothing to count, and nothing is asked
//   event  the window event sent after a change
//   read   () => Promise of what the server says (keep it the same from one render to the next)
// What was read for `of`, or null: not yet, or it couldn't be.
export default function useMenuCount({ of, event, read }) {
  const [state, setState] = useState(null); // {of, at, data}
  const { pathname } = useLocation();
  const look = useCallback(() => {
    if (!of) return;
    const at = Date.now();
    setState((s) => (s?.of === of ? { ...s, at } : { of, at, data: null }));
    read().then((data) => setState((s) => (s?.of === of ? { ...s, data } : s)))
      .catch(() => {}); // the menu says nothing rather than something wrong
  }, [of, read]);
  useEffect(() => look(), [look]);
  useEffect(() => {
    window.addEventListener(event, look);
    return () => window.removeEventListener(event, look);
  }, [event, look]);
  useEffect(() => {
    if (state?.of === of && Date.now() - state.at > EVERY_MS) look();
  }, [pathname]); // eslint-disable-line react-hooks/exhaustive-deps
  return of && state?.of === of ? state.data : null;
}
