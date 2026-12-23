"""Tags, serials and part numbers, compared however they were typed: DP-1A, dp1a and "DP 1A" are
one tag. A code is a word with a digit in it; plain words are never squashed together."""

from __future__ import annotations

import re
from difflib import SequenceMatcher


def code_key(text) -> str:
    """The letters and digits alone, in lower case: "DP-1A" is "dp1a"."""
    return "".join(ch for ch in str(text or "").lower() if ch.isalnum())


def is_code(text) -> bool:
    """Long enough, and with a digit in it, to be looked for as a tag or a serial (three
    characters: "P1" would be found inside too many)."""
    key = code_key(text)
    return len(key) >= 3 and any(ch.isdigit() for ch in key)


def code_in(query, *texts) -> bool:
    """Whether ``query`` is a code found in one of ``texts`` once both are read this way."""
    return is_code(query) and any(code_key(query) in code_key(t) for t in texts if t)


def near_name(name, names) -> str | None:
    """The one of ``names`` that ``name`` is most likely a slip for ("Pumpset 2" for "Pump set 2"),
    or None. Names whose numbers differ are different things (Pump 1 and Pump 2), never a slip."""
    numbers = re.findall(r"\d+", str(name))
    best, score = None, 0.84
    for other in names:
        if re.findall(r"\d+", str(other)) != numbers:
            continue
        near = SequenceMatcher(None, code_key(name), code_key(other)).ratio()
        if near > score:
            best, score = other, near
    return best


_SERIAL_WORDS = {"sn", "serial", "no", "number"}


def unit_key(text) -> tuple:
    """A unit's id however it was typed: "412", "0412", "SN 00412" and "s/n 412" are one key. Words and numbers
    are read apart, leading zeros and a "serial number" in front dropped; 1-01 and 10-1 stay different."""
    raw = re.sub(r"\bs\s*/\s*n\b", "sn", str(text or "").strip().lower())
    parts = re.findall(r"\d+|[^\W\d_]+", raw)
    while len(parts) > 1 and parts[0] in _SERIAL_WORDS:
        parts.pop(0)
    return tuple(p.lstrip("0") or "0" if p.isdigit() else p for p in parts)


def typed_two_ways(ids) -> list[list[str]]:
    """The ids that look like one unit typed more than one way, each group in the order met."""
    groups: dict = {}
    for one in dict.fromkeys(str(i).strip() for i in ids):
        key = unit_key(one)
        if key:
            groups.setdefault(key, []).append(one)
    return [g for g in groups.values() if len(g) > 1]
