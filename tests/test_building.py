import json

from rental_inbox.building import has_elevator, is_condo, lookup

PLUTO_ROW = json.dumps([{"bldgclass": "C7", "numfloors": "6.0000000",
                         "unitsres": "39", "yearbuilt": "1930"}])


def test_lookup_parses_pluto_row():
    seen = {}
    def fake_get(url): seen["url"] = url; return PLUTO_ROW
    out = lookup("1014400031", get=fake_get)
    assert out == {"bldg_class": "C7", "floors": 6, "units": 39, "year_built": 1930}
    assert "bbl=1014400031" in seen["url"]


def test_lookup_handles_empty_and_errors():
    assert lookup("", get=lambda u: PLUTO_ROW) is None
    assert lookup("123", get=lambda u: "[]") is None
    def boom(u): raise OSError("offline")
    assert lookup("123", get=boom) is None


def test_class_helpers_table():
    # (class, condo, elevator)
    for cls, condo, elev in [
        ("C7", False, False),      # walk-up
        ("D0", False, True),       # elevator apts
        ("R4", True, True),        # condo unit in elevator bldg
        ("R2", True, False),       # condo walk-up
        ("A1", False, False),      # house
        ("Z9", False, None),       # class doesn't say -> unknown
        ("", None, None),
    ]:
        assert is_condo(cls) == condo, cls
        assert has_elevator(cls) == elev, cls
