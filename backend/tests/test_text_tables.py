"""services/text_tables.py: bytes to text, and the separator of a header row."""
from __future__ import annotations

import pytest

from backend.services import excel, text_tables, uploads
from backend.services.text_tables import as_text, delimiter_of


@pytest.mark.parametrize("data, text", [
    (b"", ""),
    (b"a,b\n1,2\n", "a,b\n1,2\n"),
    ("temp °C,é\n".encode("utf-8"), "temp °C,é\n"),
    (b"\xef\xbb\xbfa,b\n", "a,b\n"),                      # a UTF-8 byte-order mark is dropped
    ("temp °C,é\n".encode("latin-1"), "temp °C,é\n"),     # not UTF-8: read as Latin-1
    (b"\xff\xfea\x00", "ÿþa\x00"),                         # UTF-16 isn't detected: Latin-1, byte for byte
    (bytearray(b"x;y"), "x;y"),
], ids=["empty", "ascii", "utf8", "bom", "latin1", "utf16", "bytearray"])
def test_bytes_become_text(data, text):
    assert as_text(data) == text


@pytest.mark.parametrize("value", [None, "a,b", 5, memoryview(b"a")], ids=["none", "str", "int", "memoryview"])
def test_anything_without_decode_is_refused(value):
    with pytest.raises(AttributeError):
        as_text(value)


@pytest.mark.parametrize("header, delim", [
    ("a,b,c", ","), ("a\tb\tc", "\t"), ("a;b;c", ";"), ("a|b|c", "|"),
    ("a,b\tc\td", "\t"), ("a;b,c,d", ","),
    ("a,b\tc", "\t"), ("a;b|c", ";"), ("a,b;c", ","),      # a tie goes to the first of tab, comma, semicolon, pipe
    ("abc", "\t"), ("", "\t"),                             # none of them: a tab, with a count of 0
], ids=["comma", "tab", "semicolon", "pipe", "most-tabs", "most-commas", "tie-tab", "tie-semicolon", "tie-comma",
        "one-column", "empty"])
def test_the_separator_is_the_one_the_header_has_most_of(header, delim):
    assert delimiter_of(header) == delim


def test_a_header_that_is_not_text_is_refused():
    with pytest.raises(AttributeError):
        delimiter_of(None)


def test_the_separators_and_their_order():
    assert text_tables.DELIMITERS == "\t,;|"


def test_uploads_keeps_its_name_for_the_reader():
    assert uploads.as_text is as_text
    assert excel.as_text is as_text
