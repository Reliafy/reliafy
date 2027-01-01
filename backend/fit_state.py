"""What a fitted model's ``maximum`` is worth, in one place.

SurPyval says how each maximum-likelihood fit ended:

- ``"verified"``: proven to be the best fit there is;
- ``"not proven"``: it passes every check of a maximum, and there is no proof for that model and data that
  nothing fits better. Nothing is wrong with it. (Before 0.36 these said ``"verified"`` too.)
- ``"local maximum"``: a better fit is known elsewhere, which the model may only approach;
- ``"unverified"`` and ``"no finite maximum"``: the search stopped short, or there is no best fit;
- ``"not applicable"``: not fitted by maximum likelihood.

An offset fit and a mixture say ``"local maximum"`` whatever the data, as their likelihood never has a highest
point. Their fit is the usual one, so :func:`state` calls it ``"not proven"``, as SurPyval's own ``fit_best`` does.

So ask :func:`passed` whether a fit is sound, never ``maximum == "verified"``.
"""
from __future__ import annotations

import re
from typing import Optional

from surpyval.utils.no_maximum import PASSED_CHECKS, state_of_checks


def state(model) -> Optional[str]:
    """The model's ``maximum`` as above; ``None`` for a model that has none."""
    return state_of_checks(model) if getattr(model, "maximum", None) is not None else None


def passed(model) -> bool:
    """Whether the fit reached its maximum, proven or not. True for a model that doesn't say, or that
    wasn't fitted by maximum likelihood: it has none to miss."""
    return state(model) in (*PASSED_CHECKS, "not applicable", None)


# -- a fit refused because its data have no best fit ------------------------------------------

_COVARIATE = "Merge the group with no failures into another, or leave that covariate out."
_STRESS = "Test until units fail at another stress, or choose a life model with fewer stress parameters."
_FOLLOW_UP = ("Fit the life alone, without a share that never fails, or follow the units for longer, until the "
              "failures have stopped with some still running.")
_FAILURES = "A fit needs at least one failure."
#: What to do, by what SurPyval's refusal says; its own advice is given in Python (``fixed={...}``).
_ADVICE = ((r"no unit failed", _FAILURES), (r"share that never fails|follow-up is too short", _FOLLOW_UP),
           (r"life-model parameter", _STRESS), (r"coefficients? of ", _COVARIATE))
_CODE = re.compile(r"`|\w=|\w\.\w|\w_\w")


def refusal(exc: BaseException) -> Optional[str]:
    """SurPyval's refusal of data that have no best fit (``NoFiniteMaximumError``, from 0.36 for most such data)
    in the app's words: why, as SurPyval says it, then what to do here. ``None`` for any other error."""
    if type(exc).__name__ != "NoFiniteMaximumError":
        return None
    sentences = re.split(r"(?<=[.)])\s+(?=[A-Z])", str(exc).strip())
    why, rest = sentences[0], sentences[1:]
    advice = next((text for pattern, text in _ADVICE if re.search(pattern, why)), None)
    if advice is None:
        # Keep its advice up to the first part written in Python.
        kept = []
        for sentence in rest:
            for part in re.split(r"(?=, or |; )", sentence):
                if _CODE.search(part):
                    break
                kept.append(part if kept and part[0] in ",;" else (" " if kept else "") + part)
            else:
                continue
            break
        advice = "".join(kept).strip().rstrip(",;.")
        advice = advice and advice + "."
    return f"{why.rstrip('.')}. {advice}".strip()


def reason(exc: BaseException) -> str:
    """Why a fit failed: :func:`refusal`, or the error's own message."""
    return refusal(exc) or str(exc)
