"""Work that takes seconds, kept out of the store's lock.

``GraphStore.exclusive`` holds the process's one graph lock, and every request takes that lock, whichever
workspace it's for: the graph is brought up to date with the log before anything is read (runtime.py). A
change that takes seconds to work out, as issuing a draft of a large plan does, would hold everybody up.

:func:`when_settled` works it out with nothing locked, and takes the lock only to write. It notes how far the
log had been read, does the work, and then, with the lock, looks for anything written to this workspace
since. If nothing was, what was worked out still stands, and is written before anyone else in the process
can write. If something was, it's worked out again from how things now are. After TRIES it gives up and
says so. Nothing is ever written on top of a change that wasn't there when it was worked out.

Work whose slow part is kept from one try to the next, as reading back a close is (close_events.py), can ask to
hold the lock for the last try instead (``hold_last``): what's left of it takes a moment, and in a busy
workspace giving up would mean somebody always wrote first.

The lock is one process's. Between two processes the gap is what it is for any other change: from the
last read of the log to the append that follows it.
"""

from __future__ import annotations

from typing import Callable

from backend.maintenance.core.errors import Changed, Invalid

TRIES = 3


def _written_since(m, at: int) -> bool:
    return bool(m.s.events(m.org, 1, since=at))


def when_settled(m, work_out: Callable, write: Callable, busy: Callable | None = None, hold_last: bool = False):
    """``write(work_out())`` on a workspace that didn't change in between; its answer. ``busy``: what to do
    with what was last worked out when the workspace never held still; left out, that's refused. ``hold_last``:
    the last try is worked out with the lock held, so it's never refused for that."""
    worked = None
    for left in reversed(range(TRIES)):
        if hold_last and not left:
            with m.s.exclusive():
                m._memo.clear()
                return write(work_out())
        with m.s.exclusive():  # caught up with the log
            at = m.s.applied()
        m._memo.clear()  # anything read before may be out of date
        try:
            worked = work_out()
        except Exception as err:
            # Read half before somebody's change and half after, it may have tripped over nothing real.
            if not _written_since(m, at) or (not left and isinstance(err, Invalid)):
                raise
            worked = None
            continue
        with m.s.exclusive():
            if not _written_since(m, at):
                return write(worked)
    if busy is not None and worked is not None:
        return busy(worked)
    raise Changed("Other changes kept being made here while this was being worked out, so nothing was "
                  "written. Try again.")
