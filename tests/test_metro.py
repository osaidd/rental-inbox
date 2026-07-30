from rental_inbox.metro import _stations, haversine_m, nearest


def test_nearest_at_a_station_is_that_station():
    s = _stations()[0]
    name, lines, walk = nearest(s["lat"], s["lng"])
    assert name == s["name"] and lines == s["lines"]
    assert walk < 0.1                       # standing on it


def test_nearest_upper_east_side_is_a_lexington_area_stop():
    name, lines, walk = nearest(40.7645, -73.9612)   # E 66th-ish
    assert any(x in name for x in ("68 St", "Lexington", "59 St"))
    assert 0 < walk < 15


def test_nearest_none_for_missing_coords():
    assert nearest(None, None) is None


def test_haversine_sanity():
    # ~1 degree of latitude ≈ 111km
    assert abs(haversine_m(40.0, -73.9, 41.0, -73.9) - 111_000) < 2_000
