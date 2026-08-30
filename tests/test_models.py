from rental_inbox.hunt.config import Config, Search
from rental_inbox.hunt.score import matches, priority

from rental_inbox.models import Listing


def test_superset_listing_works_with_nyc_hunt_scoring():
    l = Listing(url="u", source="streeteasy", search_type="", price=3000,
                neighborhood="Chelsea", beds=1, baths=1, broker="X Realty",
                image_url="http://img", open_house=True, update_label="Price Drop")
    s = Search("one", 3600, 0, 2, 1)
    cfg = Config(move_in="", tier1=["Chelsea"], tier2=[], searches=[s])
    assert matches(l, s) is True
    assert priority(l, s, cfg) == "high"     # tier1 + fee headroom + window
    assert l.broker == "X Realty" and l.open_house is True


def test_no_fee_preferred_gates_the_fee_credit():
    # priced AT max_price -- no headroom, so only the no-fee credit can carry it
    l = Listing(url="u", source="streeteasy", search_type="", price=3600,
                neighborhood="Chelsea", beds=1, baths=1, no_fee=True)
    s = Search("one", 3600, 0, 2, 1)
    cfg_default = Config(move_in="", tier1=["Chelsea"], tier2=[], searches=[s])
    cfg_off = Config(move_in="", tier1=["Chelsea"], tier2=[], searches=[s],
                     no_fee_preferred=False)
    assert priority(l, s, cfg_default) == "high"    # default True still credits no-fee
    assert priority(l, s, cfg_off) == "medium"       # OFF: no headroom, no credit -> drops
