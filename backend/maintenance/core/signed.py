"""Who made a change, as its event keeps it (who_did.py): the projectors' half."""

from __future__ import annotations


def signature(p: dict) -> dict:
    """``{by, by_name}`` from an event's payload, as far as it says. Events from before Dec 2026 say neither,
    and project to what they always did."""
    return {k: p[k] for k in ("by", "by_name") if p.get(k)}
