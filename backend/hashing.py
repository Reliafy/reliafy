"""The stored form of a secret — the single definition.

A token, a share key or a reset code is never stored as it was issued: what
is stored, and what a presented one is compared with, is its SHA-256.
:func:`sha256_hex` is that one step. Changing it would lock out every token
already issued, so it doesn't change.
"""

from __future__ import annotations

import hashlib


def sha256_hex(text: str) -> str:
    """The SHA-256 of ``text`` (UTF-8), as 64 lower-case hex characters."""
    return hashlib.sha256(text.encode()).hexdigest()
