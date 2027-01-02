"""Names and literals for a downloaded script: file names, safe docstring and comment text,
Python literals, and the variable names blocks get.
"""

from __future__ import annotations

import builtins
import json
import keyword
import re
import textwrap
import unicodedata
from functools import lru_cache
from typing import Any, Optional

from backend.fitting import DISTRIBUTIONS

# Names the script itself uses at module level; block variables avoid them
# (as well as keywords and builtins such as ``filter`` or ``input``).
_RESERVED = {
    "np", "os", "json", "surv", "plt", "rbd", "rbd_independent", "main",
    "missing_model", "voting_gate", "pinned_stand_in", "mean_time_to_failure", "b_life",
    "save_results", "results", "exact_over_window", "node_states", "window_mean",
}


# ---------------------------------------------------------------------------
# Small formatting helpers
# ---------------------------------------------------------------------------
def slugify(name: str) -> str:
    """A safe, importable file stem for a diagram name."""
    text = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore")
    slug = re.sub(r"[^a-z0-9]+", "_", text.decode("ascii").lower()).strip("_")
    if len(slug) > 60:  # trim at a word boundary
        slug = slug[:61].rsplit("_", 1)[0] or slug[:60]
    if not slug:
        return "reliability_block_diagram"
    return slug if not slug[0].isdigit() else f"rbd_{slug}"


def filename(name: str) -> str:
    """The download file name for a diagram called ``name``."""
    return f"{slugify(name)}.py"


def _one_line(text: Any) -> str:
    """Collapse whitespace/control characters so text is safe in a comment."""
    out = "".join(" " if unicodedata.category(c)[0] == "C" else c for c in str(text))
    return re.sub(r"\s+", " ", out).strip()


def _doc_text(text: Any) -> str:
    """``text`` made safe inside the script's triple-quoted docstring: one
    line, backslashes as ``/`` and every run of double quotes as single
    quotes, so it can't end the docstring or start an escape sequence."""
    out = _one_line(text).replace("\\", "/")
    return re.sub(r'"{2,}', lambda m: "'" * len(m.group()), out)


def _lit(value: Any) -> str:
    """A Python literal for an id/label, double-quoted for strings (a JSON
    string is also a valid Python string literal)."""
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    return repr(value)


def _num(value: Any) -> str:
    """A float literal that round-trips exactly (``repr``)."""
    return repr(float(value))


def _comment(text: str, indent: str = "") -> list[str]:
    """``text`` as ``#`` comment lines wrapped to 79 columns."""
    return [
        f"{indent}# {ln}"
        for ln in textwrap.wrap(
            _one_line(text), width=77 - len(indent),
            break_long_words=False, break_on_hyphens=False,
        )
    ]


def _str_lines(text: str, indent: str) -> list[str]:
    """A long string literal split into implicitly concatenated pieces."""
    pieces = textwrap.wrap(
        _one_line(text), width=max(79 - len(indent) - 4, 30),
        drop_whitespace=False, break_long_words=True, break_on_hyphens=False,
    ) or [""]
    return [f"{indent}{_lit(piece)}" for piece in pieces]


class _Names:
    """Stable, unique snake_case identifiers derived from block labels."""

    def __init__(self):
        self.used: set[str] = set(_RESERVED)

    def make(self, label: str, fallback: str = "block") -> str:
        text = unicodedata.normalize("NFKD", label or "").encode("ascii", "ignore")
        base = re.sub(r"[^a-z0-9]+", "_", text.decode("ascii").lower()).strip("_")
        base = base[:40].rstrip("_") or fallback
        if base[0].isdigit():
            base = f"{fallback}_{base}"
        if keyword.iskeyword(base) or base in dir(builtins):
            base = f"{base}_block"
        name, i = base, 2
        while name in self.used:
            name = f"{base}_{i}"
            i += 1
        self.used.add(name)
        return name


@lru_cache(maxsize=None)
def _surpyval_attr(dist_id: str) -> Optional[str]:
    """The ``surpyval.<Name>`` attribute of a distribution in DISTRIBUTIONS."""
    import surpyval

    entry = DISTRIBUTIONS.get(dist_id)
    if entry is None:
        return None
    for attr in sorted(dir(surpyval)):
        if getattr(surpyval, attr, None) is entry["dist"]:
            return attr
    return None
