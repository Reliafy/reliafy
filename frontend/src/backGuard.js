// The browser's Back and Forward, held while a page has changes not kept (useLeaveGuard asks with it).
// The app runs on a plain BrowserRouter, which has no route blocker, and by the time a page hears of
// Back (popstate) the address has already moved. So the event is kept from the router (the page stays
// drawn), the address is put back where it was, the question is asked, and a yes makes the move again.
//
// The listener has to be on the window before the router's: Chrome calls a window's listeners in the
// order they were added, capture or not. So this module adds it as it loads, and main.jsx imports it.
//
// The router numbers its entries (history.state.idx), which says how far a move went; with no number
// (an entry that isn't the router's) it's taken as one step Back.
export function stepsMoved(from, to) {
  return Number.isInteger(from) && Number.isInteger(to) && from !== to ? to - from : -1;
}

// `hold(guard)` adds a guard and returns what takes it off. A guard: `at()`, { pathname, idx } of the
// entry it's on; `isDirty()` and `ask()` as useLeaveGuard's (ask resolves true to leave); `anyMove()`
// true to hold a move within the page too (another of its tabs), as a pane over the whole screen does.
export function createBackGuard(win) {
  const guards = new Set();
  let restored = null; // what to do once the address is back where it was
  let asking = false;
  let passing = false;
  // Each with something to lose is asked in turn, the newest first: an open dialog, then its page.
  // Resolves true to leave; false at once when a question is already up (Back pressed again).
  const askEach = async (dirty) => {
    if (asking) return false;
    asking = true;
    try {
      for (const g of dirty) if (!(await g.ask())) return false;
    } finally {
      asking = false;
    }
    return true;
  };
  const askAll = async (dirty, steps) => {
    if (!(await askEach(dirty))) return;
    passing = true;
    win.history.go(steps);
  };
  win.addEventListener("popstate", (e) => {
    if (passing) { passing = false; return; }
    if (restored) {
      e.stopImmediatePropagation();
      const next = restored;
      restored = null;
      next();
      return;
    }
    const dirty = [...guards].reverse().filter((g) => g.isDirty() && (g.anyMove?.() || g.at().pathname !== win.location.pathname));
    if (!dirty.length) return;
    e.stopImmediatePropagation();
    const steps = stepsMoved(dirty[0].at().idx, win.history.state?.idx);
    restored = () => askAll(dirty, steps);
    win.history.go(-steps);
  }, true);
  return {
    // A question asked for another reason (a link, a dialog's Escape), with Back held while it's up:
    // Back then would have asked it a second time, and left the second one over the next page.
    // Resolves false at once when a question is already up.
    async question(ask) {
      if (asking) return false;
      asking = true;
      try {
        return await ask();
      } finally {
        asking = false;
      }
    },
    // Leaving by something that isn't a link or Back (changing workspace): true when nothing would be
    // lost, or the person says so.
    leave: () => askEach([...guards].reverse().filter((g) => g.isDirty())),
    hold(guard) {
      guards.add(guard);
      return () => { guards.delete(guard); };
    },
  };
}

export const backGuard = typeof window === "undefined" || !window.addEventListener ? null : createBackGuard(window);
