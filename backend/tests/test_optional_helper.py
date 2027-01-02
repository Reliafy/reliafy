"""backend/optional.py: an optional part left out is logged with a reference."""

import logging

from backend import optional


def test_a_refusal_by_the_maths_is_one_info_line_with_a_reference(caplog):
    caplog.set_level(logging.DEBUG, logger="reliafy.optional")
    try:
        raise ValueError("no likelihood")
    except Exception:
        ref = optional.left_out("tests.band")
    [rec] = [r for r in caplog.records if r.name == "reliafy.optional"]
    assert rec.levelno == logging.INFO and ref in rec.getMessage() and "tests.band" in rec.getMessage()
    assert rec.exc_info is None


def test_an_unexpected_error_is_logged_with_its_traceback_once_then_quietly(caplog):
    caplog.set_level(logging.DEBUG, logger="reliafy.optional")
    before = optional.counts().get("tests.importance", 0)
    for _ in range(3):
        try:
            {}["missing"]
        except Exception:
            optional.left_out("tests.importance")
    recs = [r for r in caplog.records if r.name == "reliafy.optional"]
    assert [r.levelno for r in recs] == [logging.ERROR, logging.DEBUG, logging.DEBUG]
    assert recs[0].exc_info is not None
    assert optional.counts()["tests.importance"] == before + 3
