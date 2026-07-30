from rental_inbox.geogates import GeoGates, load_gates, outside_geo, outside_text

MN = GeoGates(borough_digits=frozenset({"1"}), bounds=None)
ALL = GeoGates(borough_digits=frozenset("12345"), bounds=None)


class L:  # minimal listing stand-in
    def __init__(self, address="", neighborhood=""):
        self.address, self.neighborhood = address, neighborhood


def test_borough_gate_by_bbl_digit():
    assert outside_geo("3012340001", None, None, MN) == "outside selected boroughs"
    assert outside_geo("1014400031", None, None, MN) is None
    assert outside_geo("3012340001", None, None, ALL) is None


def test_bounds_gate():
    g = GeoGates(frozenset({"1"}), bounds=(40.70, -74.02, 40.80, -73.93))
    assert outside_geo("1", 40.85, -73.95, g) == "outside the drawn area"
    assert outside_geo("1", 40.75, -73.99, g) is None
    assert outside_geo("1", None, None, g) is None      # no coords yet -> pass


def test_text_prescreen_only_for_unselected_boroughs():
    assert outside_text(L(neighborhood="Williamsburg, Brooklyn"), MN)
    assert not outside_text(L(neighborhood="Williamsburg, Brooklyn"), ALL)
    assert outside_text(L(address="Hoboken NJ"), ALL)   # NJ/Yonkers always out


def test_load_gates_legacy_max_lat(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('[hunt]\nmax_lat = 40.80\n[[search]]\nname="x"\nmax_price=1\n')
    g = load_gates(p)
    assert g.borough_digits == frozenset({"1"})         # legacy = Manhattan-only
    assert g.bounds == (None, None, 40.80, None) or g.bounds[2] == 40.80


def test_load_gates_new_keys_and_default(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('[hunt]\nboroughs=["brooklyn","queens"]\n'
                 'bounds=[40.60,-74.05,40.75,-73.80]\n[[search]]\nname="x"\nmax_price=1\n')
    g = load_gates(p)
    assert g.borough_digits == frozenset({"3", "4"})
    assert g.bounds == (40.60, -74.05, 40.75, -73.80)
    p.write_text('[[search]]\nname="x"\nmax_price=1\n')  # nothing set
    assert load_gates(p).borough_digits == frozenset("12345")  # public default: all NYC
