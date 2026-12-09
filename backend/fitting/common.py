"""What every part of fitting shares: its two errors, its logger and a small text helper."""

from __future__ import annotations

import logging


class ModelNotFound(KeyError):
    """Raised when an evaluate request references an unknown/expired model."""


class FitError(ValueError):
    """Raised when the uploaded data cannot be turned into a fitted model."""


logger = logging.getLogger("backend.fitting")


def _join_names(names: list) -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]
