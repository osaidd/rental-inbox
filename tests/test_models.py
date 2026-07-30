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
