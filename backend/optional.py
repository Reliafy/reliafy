"""Optional parts of a result that couldn't be worked out: logged, never silent.

A fit, a forecast or a diagram's analysis has parts it can do without (a
confidence band, a diagnostic, a test, an importance measure): when one can't
be worked out the result goes out without it, rather than failing whole. The
``except Exception`` that does that also catches programming errors and changes
in a package's API, which would then make the part vanish with no trace. So
every such handler calls :func:`left_out`:

    try:
        lower, upper = band(...)
    except Exception:  # noqa: BLE001 - the band is optional
        left_out("recurrent.mcf_band")
        lower = upper = None

What it logs depends on what was raised:

* a refusal by the maths (``ValueError``, ``ArithmeticError``, a linear-algebra
  error, ``RuntimeError`` from an optimiser, ``NotImplementedError``): an INFO
  line with the site and an error reference. These are expected on some data.
* anything else (``TypeError``, ``AttributeError``, ``KeyError``, ``ImportError``...),
  which is usually a bug or a package that changed: ERROR with the traceback.

Each site logs that way the first time it meets each kind of exception in a
request; after that (a loop over thousands of draws, say) at DEBUG, and counted.
The ERROR is for the first time in the process, INFO in later requests.

A handler that isn't dropping part of a result but falls back to something as
good (a default, a cached value, "not one of those") calls :func:`noted`: an
INFO line at most, whatever was raised. One that must stay silent (logging's own
code) says so: ``# quiet: why``. ``test_no_silent_handlers.py`` holds every
``except Exception`` to one of these.

:func:`counts` gives how often each site has left something out since the
process started.
"""

from __future__ import annotations

import logging
import sys
import threading
from collections import Counter

logger = logging.getLogger("reliafy.optional")

_lock = threading.Lock()
_counts: Counter = Counter()
_traced: set[tuple[str, str]] = set()


def _expected(exc: BaseException) -> bool:
    if type(exc).__name__ == "_NoSimulation":  # rbd_analysis: the run gave nothing to read, on purpose
        return True
    if isinstance(exc, (ValueError, ArithmeticError, NotImplementedError, RuntimeError)):
        return True
    # numpy.linalg.LinAlgError and scipy's errors without importing either here.
    return type(exc).__name__ in ("LinAlgError", "OptimizeWarning", "IntegrationWarning")


def left_out(where: str, exc: BaseException | None = None) -> str:
    """Record that the optional part ``where`` ("module.part") was left out
    because of ``exc`` (default: the exception being handled). Returns the
    error reference the log line carries."""
    from backend.structured_log import first_in_request, new_error_id

    if exc is None:
        exc = sys.exc_info()[1]
    ref = new_error_id()
    kind = type(exc).__name__ if exc is not None else "unknown"
    with _lock:
        _counts[where] += 1
        first = (where, kind) not in _traced
        _traced.add((where, kind))
    extra = {"error_id": ref, "where": where, "failure": exc}
    if not first_in_request(("left out", where, kind)):
        # Seen here before (a loop over draws, say): counted, and logged quietly.
        logger.debug("Optional part %s left out again: %s (ref %s)", where, kind, ref, extra=extra)
    elif exc is None or _expected(exc) or not first:
        logger.info("Optional part %s left out: %s: %s (ref %s)", where, kind, str(exc)[:300], ref, extra=extra)
    else:
        logger.error("Optional part %s left out by an unexpected %s (ref %s)", where, kind, ref, exc_info=exc,
                     extra=extra)
    return ref


def noted(where: str, exc: BaseException | None = None) -> None:
    """Record that ``where`` ("module.function") met ``exc`` (default: the
    exception being handled) and carried on with its fallback."""
    from backend.structured_log import first_in_request

    if exc is None:
        exc = sys.exc_info()[1]
    kind = type(exc).__name__ if exc is not None else "unknown"
    with _lock:
        _counts[where] += 1
    if first_in_request(("noted", where, kind)):
        logger.info("Carried on in %s after %s", where, kind, extra={"where": where, "failure": exc})


def counts() -> dict[str, int]:
    """How many times each site has left its part out in this process."""
    with _lock:
        return dict(_counts)
