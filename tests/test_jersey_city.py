"""Jersey City end-to-end: gates + ingest. Bronx/Queens verification pins.
Mirrors test_ingest.py's Config/Store construction (_cfg(tmp_path) + Store(tmp_path/...))."""
import pathlib
import shutil

from rental_inbox import geogates, ingest
from rental_inbox.config import load
from rental_inbox.models import Listing
from rental_inbox.store import Store

EXAMPLE = pathlib.Path(__file__).parents[1] / "config.example.toml"

JC_GATES = geogates.GeoGates(frozenset({"J"}), None)
BQ_GATES = geogates.GeoGates(frozenset({"2", "4"}), None)
MN_JC_GATES = geogates.GeoGates(frozenset({"1", "J"}), None)


def _cfg(tmp_path):
    p = tmp_path / "config.toml"
    shutil.copy(EXAMPLE, p)
    return load(p)


def _listing(address, neighborhood, price=2500):
    return Listing(url="", source="test", search_type="", price=price,
                   address=address, neighborhood=neighborhood, beds=1.0, baths=1.0)


def test_jc_selected_keeps_jc_drops_rest(tmp_path):
    cfg, _ = _cfg(tmp_path)
    store = Store(tmp_path / "data.db")
    stats = ingest.ingest_listings(cfg, store, [
        _listing("340 Newark Ave", "Jersey City"),
        _listing("1 Center St", "Newark, NJ"),
        _listing("200 W 38 St", "Hell's Kitchen, Manhattan"),
    ], gates=JC_GATES)
    assert stats["new"] == 1
    assert stats["skipped"] == 2


def test_bronx_queens_selected_keep_their_listings(tmp_path):
    cfg, _ = _cfg(tmp_path)
    store = Store(tmp_path / "data.db")
    stats = ingest.ingest_listings(cfg, store, [
        _listing("100 E Fordham Rd", "Fordham, Bronx"),
        _listing("30-10 36th Ave", "Astoria, Queens"),
        _listing("200 Bedford Ave", "Williamsburg, Brooklyn"),
    ], gates=BQ_GATES)
    assert stats["new"] == 2
    assert stats["skipped"] == 1


def test_bronx_queens_craigslist_areas():
    assert ingest._craigslist_areas(BQ_GATES) == ("brx", "que")


def test_starvation_per_side_cap_lets_both_sides_through(tmp_path):
    """Live-verified starvation: with one bucket keyed only by search, a flood
    of Manhattan HIGHs fills the cap before any JC row is considered (JC rows
    sort after HIGH). Splitting the bucket by Hudson side means one Manhattan
    HIGH and one JC MEDIUM in the same [[search]] both fit under cap=1."""
    cfg, _ = _cfg(tmp_path)
    store = Store(tmp_path / "data.db")
    stats = ingest.ingest_listings(cfg, store, [
        _listing("200 W 23rd St", "Chelsea"),         # Manhattan tier1 -> high
        _listing("1 Exchange Pl", "Jersey City"),     # JC tier2 -> medium
    ], gates=MN_JC_GATES, new_limit=1)
    assert stats["new"] == 2   # each side gets its own cap slot


def test_cap_still_binds_within_a_side(tmp_path):
    """Two JC rows in the same search still compete for the same (search,
    side) slot -- the per-side split doesn't turn off capping altogether."""
    cfg, _ = _cfg(tmp_path)
    store = Store(tmp_path / "data.db")
    stats = ingest.ingest_listings(cfg, store, [
        _listing("1 Exchange Pl", "Jersey City"),
        _listing("2 Exchange Pl", "Jersey City"),
    ], gates=JC_GATES, new_limit=1)
    assert stats["new"] == 1
    assert stats["skipped"] == 1
