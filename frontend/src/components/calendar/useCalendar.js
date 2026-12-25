import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { getCalendar } from "../../api.js";

// How long the page waits for the whole answer before it asks for the jobs alone, which is quick: working out
// every visit takes seconds the first time, in a workspace with thousands of assets.
const PATIENCE = 700;

// What's on the days asked for. The last answer stays while the next one is fetched, so the page doesn't
// jump. {read, error, busy, reload(), setRead}. `ask`: {start, end, perDay, ...narrow}, kept by its text.
export function useCalendarDays(ask) {
  const key = JSON.stringify(ask);
  const [read, setRead] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(true);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    let whole = false;
    const wanted = JSON.parse(key);
    setBusy(true);
    setError(null);
    const quick = setTimeout(() => {
      getCalendar({ ...wanted, visits: false }).then((r) => { if (live && !whole) setRead((was) => (was?.visits && was.key === key ? was : { ...r, key })); }, () => {});
    }, PATIENCE);
    getCalendar(wanted).then((r) => { whole = true; if (live) { setRead({ ...r, key }); setBusy(false); } },
      (e) => { whole = true; if (live) { setError(e); setBusy(false); } }).finally(() => clearTimeout(quick));
    return () => { live = false; clearTimeout(quick); };
  }, [key, attempt]);
  const reload = useCallback(() => setAttempt((n) => n + 1), []);
  return { read, error, busy, reload, setRead };
}

// Whether what `ref` holds is narrower than `width` px: seven days side by side need room, whatever the window.
export function useNarrow(ref, width) {
  const [narrow, setNarrow] = useState(() => window.innerWidth < width);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    // Hidden (the page still loading) it has no width, which says nothing.
    const measure = () => { if (el.clientWidth) setNarrow(el.clientWidth < width); };
    measure();
    const seen = new ResizeObserver(measure);
    seen.observe(el);
    return () => seen.disconnect();
  }, [ref, width]);
  return narrow;
}

// Dragging an entry over the days, and carrying one from the keyboard. Both end in `put(entry, day)`.
//   canMove(entry, day) → {ok, why}; range {start, end}: the days on show; next(day, key, range): an arrow's day
//   say(words)  read out as it's carried; refuse(why)  shown when it's let go on a day it can't go
export function useMoving({ canMove, range, next, put, say, refuse, words, today }) {
  const [drag, setDrag] = useState(null); // {entry, over}
  const [carry, setCarry] = useState(null); // {entry, to}
  const landed = useRef(false);
  const same = (a, b) => !!a && a.kind === b.kind && a.id === b.id && a.on === b.on;
  const finish = (entry, day) => {
    if (!day || day === entry.on) return;
    const can = canMove(entry, day);
    if (can.ok) put(entry, day);
    else refuse(can.why);
  };
  return {
    drag: {
      entry: drag?.entry, over: drag?.over, is: (e) => same(drag?.entry, e),
      start: (entry) => { landed.current = false; setCarry(null); setDrag({ entry, over: null }); },
      enter: (day) => setDrag((d) => (d && d.over !== day ? { ...d, over: day } : d)),
      put: (day) => { landed.current = true; const { entry } = drag; setDrag(null); finish(entry, day); },
      // Not dropped: let go on a day it can't go to, which says why, or given up (Escape, or off the days).
      end: () => {
        if (drag?.over && !landed.current && drag.over !== drag.entry.on) {
          const can = canMove(drag.entry, drag.over);
          if (!can.ok) refuse(can.why);
        }
        setDrag(null);
      },
    },
    carry: {
      entry: carry?.entry, to: carry?.to, is: (e) => same(carry?.entry, e),
      drop: () => setCarry(null),
      key: (ev, entry) => {
        if (!same(carry?.entry, entry)) {
          if (ev.key !== " ") return;
          ev.preventDefault();
          const to = entry.on && entry.on >= today ? entry.on : today;
          const start = to < range.start ? range.start : to > range.end ? range.end : to;
          setCarry({ entry, to: start });
          say(`Picked up. ${words(entry, start)}`);
          return;
        }
        const to = next(carry.to, ev.key, range);
        if (to) {
          setCarry({ entry, to });
          say(words(entry, to));
        } else if (ev.key === "Enter" || ev.key === " ") {
          setCarry(null);
          finish(entry, carry.to);
        } else if (ev.key === "Escape") {
          setCarry(null);
          say("Left where it was.");
        } else if (!ev.key.startsWith("Arrow")) return;
        ev.preventDefault();
        ev.stopPropagation();
      },
    },
  };
}
