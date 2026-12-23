"""Startup work that one worker process does for all of them.

``uvicorn --workers N`` starts N processes on one machine, and each runs the
app's startup. Work that writes shared state (seeding the samples) should run
once: the first process to take a lock file does it, and the others wait for
it to finish and then skip it, so none of them serves a request before it is
done. A lone process (Cloud Run, a plain ``uvicorn``) always takes the lock.

The lock is an advisory ``flock`` on a file in the temporary directory, named
for the database, so two installs on one machine with their own databases
don't wait for each other. It is released when the work ends or the process
dies. Where ``fcntl`` doesn't exist (Windows) the work just runs, and so it
does with no database configured: the in-memory one belongs to its process, so
what another process wrote to its own isn't here (two installs started at the
same moment, and one came up with no samples).
"""

from __future__ import annotations

import hashlib
import logging
import os
import tempfile
from contextlib import contextmanager

logger = logging.getLogger(__name__)


def _lock_path(name: str) -> str:
    from backend import config

    where = f"{getattr(config, 'MONGODB_URI', '') or ''}|{getattr(config, 'MONGODB_DB', '') or ''}"
    tag = hashlib.sha256(where.encode()).hexdigest()[:16]
    return os.path.join(tempfile.gettempdir(), f"reliafy-{name}-{tag}.lock")


@contextmanager
def once(name: str):
    """``with once("seed") as first:`` -- ``first`` is True in the process that
    should do the work; the others block until it is done, then get False."""
    from backend import config

    if not getattr(config, "MONGODB_URI", None):
        yield True
        return
    try:
        import fcntl
    except ImportError:  # pragma: no cover - Windows: no other workers to share with
        yield True
        return
    try:
        handle = open(_lock_path(name), "a+")
    except OSError:  # pragma: no cover - an unwritable temp dir: just do it
        logger.warning("No lock file for %s; running it in this process", name)
        yield True
        return
    with handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            # Another worker is doing it: wait for it to finish, then skip.
            fcntl.flock(handle, fcntl.LOCK_EX)
            fcntl.flock(handle, fcntl.LOCK_UN)
            logger.info("%s: done by another worker", name)
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
