"""Tags and serials compared however they were typed (backend/codes.py)."""

from backend.codes import code_in, code_key, is_code, near_name, typed_two_ways, unit_key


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


def test_near_name_offers_a_slip_and_never_another_number():
    names = ["Pump set 1", "Pump set 2", "Inlet screen"]
    assert near_name("Pumpset 2", names) == "Pump set 2"
    assert near_name("Inlet scren", names) == "Inlet screen"
    assert near_name("Pump set 3", names) is None
    assert near_name("Chlorine store", names) is None


def test_a_serial_typed_two_ways_is_one_unit():
    assert unit_key("412") == unit_key("0412") == unit_key("SN 00412") == unit_key("s/n 412") == unit_key("SN00412")
    assert unit_key("Weather Radar") == unit_key("weather radar")
    assert unit_key("1-01") != unit_key("10-1")  # numbers are read apart, never run together
    assert unit_key("412A") != unit_key("412") and unit_key("SN") != unit_key("NO")
    assert unit_key("0") == ("0",) and unit_key(None) == ()
    assert typed_two_ways(["402", "412", "SN 00412", "412", "0407", "SN 00408"]) == [["412", "SN 00412"]]
    assert typed_two_ways(["Pump 1", "Pump 2", "--", "??"]) == []
