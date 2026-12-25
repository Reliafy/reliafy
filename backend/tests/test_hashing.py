"""backend/hashing.py: the stored form of a token."""
from __future__ import annotations

import hashlib
import importlib

import pytest

from backend.hashing import sha256_hex

KNOWN = [
    ("", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"),
    ("abc", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"),
    ("rk_live_0123456789", hashlib.sha256(b"rk_live_0123456789").hexdigest()),
    ("naïve ☃", hashlib.sha256("naïve ☃".encode("utf-8")).hexdigest()),
]


@pytest.mark.parametrize("text, digest", KNOWN, ids=["empty", "abc", "token", "non-ascii"])
def test_the_digest_is_sha256_of_the_utf8_text_in_hex(text, digest):
    got = sha256_hex(text)
    assert got == digest
    assert len(got) == 64 and got == got.lower()


@pytest.mark.parametrize("value", [None, 5, b"abc", ["a"]], ids=["none", "int", "bytes", "list"])
def test_anything_but_text_is_refused(value):
    with pytest.raises(AttributeError):
        sha256_hex(value)


def test_text_that_cannot_be_encoded_is_refused():
    with pytest.raises(UnicodeEncodeError):
        sha256_hex("\ud800")


ALIASES = [("backend.local_accounts", "_digest"), ("backend.maintenance.documents", "_hash"),
           ("backend.maintenance.photos", "_hash"), ("backend.services.tokens", "_hash"),
           ("backend.services.oauth", "_hash")]


@pytest.mark.parametrize("module, name", ALIASES, ids=[m.rsplit(".", 1)[1] for m, _ in ALIASES])
def test_each_modules_name_is_the_shared_helper(module, name):
    assert getattr(importlib.import_module(module), name) is sha256_hex
