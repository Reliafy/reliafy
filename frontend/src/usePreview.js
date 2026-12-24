import { useEffect, useRef, useState } from "react";

// A preview asked again as a form changes: `ask(body)` a moment after the last change, the latest
// answer kept (an older one arriving late is dropped), the last good answer still shown while the
// next is on its way. {shown, error, waiting, retry}; `body` null asks nothing.
const PAUSE_MS = 350;

export default function usePreview(ask, body) {
  const [state, setState] = useState({ shown: null, error: null, waiting: !!body });
  const [attempt, setAttempt] = useState(0);
  const key = body ? JSON.stringify(body) : null;
  const asking = useRef(ask);
  asking.current = ask;
  useEffect(() => {
    if (!key) {
      setState((s) => ({ ...s, waiting: false }));
      return undefined;
    }
    let on = true;
    setState((s) => ({ ...s, waiting: true }));
    const t = setTimeout(() => {
      asking.current(JSON.parse(key)).then((shown) => on && setState({ shown, error: null, waiting: false }),
        (error) => on && setState((s) => ({ ...s, error, waiting: false })));
    }, PAUSE_MS);
    return () => { on = false; clearTimeout(t); };
  }, [key, attempt]);
  return { ...state, retry: () => setAttempt((n) => n + 1) };
}
