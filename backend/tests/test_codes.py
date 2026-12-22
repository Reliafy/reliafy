"""Tags and serials compared however they were typed (backend/codes.py)."""

from backend.codes import code_in, code_key, is_code


def test_a_tag_is_the_same_with_or_without_its_dashes():
    assert code_key("DP-1A") == code_key("dp1a") == code_key(" DP 1A ") == "dp1a"
    assert code_key(None) == ""


def test_only_a_word_with_a_digit_and_three_characters_is_a_code():
    assert is_code("DP-1A") and is_code("101")
    assert not is_code("pump") and not is_code("P1") and not is_code("")


def test_code_in_looks_inside_each_text_alone():
    assert code_in("dp1a", "Dosing pump", "DP-1A")
    assert not code_in("dp1a", "DP-1", "A")  # not across two of them
    assert not code_in("dosing", "Dosing pump")
