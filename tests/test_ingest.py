import pathlib
import shutil

from rental_inbox.hunt.models import Listing

from rental_inbox.config import load
from rental_inbox.ingest import classify, ingest, pull, summary_line
from rental_inbox.store import Store

FIXTURE = (pathlib.Path(__file__).parent / "fixtures" / "streeteasy_alert.html").read_text()
EXAMPLE = pathlib.Path(__file__).parents[1] / "config.example.toml"


def _cfg(tmp_path):
    p = tmp_path / "config.toml"
    shutil.copy(EXAMPLE, p)
    return load(p)


def test_ingest_real_fixture_classifies_and_scores(tmp_path):
    cfg, _ = _cfg(tmp_path)
    store = Store(tmp_path / "data.db")
    emails = [("streeteasy", FIXTURE)]
    stats = ingest(cfg, store, emails)
    # all 5 are 2bed/1bath $3575-4800 -> match one_two_br (beds 1-2, baths>=1, <=5000)
    assert stats["found"] == 5 and stats["new"] == 5 and stats["skipped"] == 0
    # Lenox Hill + Gramercy Park are tier1 & fee_ok -> high; the other 3 tier2 -> medium
    assert stats["high"] == 2 and stats["medium"] == 3 and stats["low"] == 0
    assert all(r["search_type"] == "one_two_br" for r in store.active())


def test_reingest_is_all_dup(tmp_path):
    cfg, _ = _cfg(tmp_path)
    store = Store(tmp_path / "data.db")
    ingest(cfg, store, [("streeteasy", FIXTURE)])
    stats = ingest(cfg, store, [("streeteasy", FIXTURE)])
    assert stats["new"] == 0 and stats["dup"] == 5


def test_classify_drops_out_of_caps(tmp_path):
    cfg, _ = _cfg(tmp_path)
    over = Listing(url="", source="streeteasy", search_type="", price=9000,
                   address="1 Rich St", neighborhood="Tribeca", beds=3, baths=3)
    assert classify(over, cfg) is None


def test_pull_uses_injected_fetch(tmp_path):
    cfg, imap = _cfg(tmp_path)
    store = Store(tmp_path / "data.db")
    stats = pull(cfg, imap, store, fetch=lambda im, password=None: [("streeteasy", FIXTURE)])
    assert stats["new"] == 5
    assert "found=5 new=5" in summary_line(stats)


def test_pull_clears_old_new_flag_and_marks_fresh(tmp_path):
    cfg, imap = _cfg(tmp_path)
    store = Store(tmp_path / "d.db")
    ingest(cfg, store, [("streeteasy", FIXTURE)])
    assert all(r["is_new"] == 1 for r in store.active())
    pull(cfg, imap, store, fetch=lambda im, password=None: [])
    assert all(r["is_new"] == 0 for r in store.active())


def test_failed_fetch_does_not_wipe_new_flags(tmp_path):
    import pytest
    from rental_inbox.mail import MailError
    cfg, imap = _cfg(tmp_path)
    store = Store(tmp_path / "d.db")
    ingest(cfg, store, [("streeteasy", FIXTURE)])
    def boom(im, password=None): raise MailError("login failed")
    with pytest.raises(MailError):
        pull(cfg, imap, store, fetch=boom)
    assert all(r["is_new"] == 1 for r in store.active())   # freshness preserved


def test_run_sources_gating_and_isolation(tmp_path):
    from rental_inbox.ingest import run_sources
    from rental_inbox.models import Listing
    cfg, _ = _cfg(tmp_path)
    store = Store(tmp_path / "s.db")
    good = [Listing(url="", source="craigslist", search_type="", price=3900,
                    address="1 Ok St #2", neighborhood="Lenox Hill", beds=2, baths=1)]
    fetchers = {"craigslist": lambda c: good, "boom": lambda c: 1/0}
    stats, failed = run_sources(cfg, store, {"craigslist": True, "boom": True}, fetchers)
    assert stats["new"] == 1 and failed == ["boom"]
    # disabled source never runs
    stats2, failed2 = run_sources(cfg, store, {"craigslist": False}, {"craigslist": lambda c: 1/0})
    assert stats2["found"] == 0 and failed2 == []


def test_new_per_check_cap_keeps_best_and_still_updates_dups(tmp_path):
    from rental_inbox.ingest import ingest_listings
    from rental_inbox.models import Listing
    cfg, _ = _cfg(tmp_path)
    store = Store(tmp_path / "s.db")
    def L2(i, price, hood="Lenox Hill"):
        return Listing(url="", source="craigslist", search_type="", price=price,
                       address=f"{i} Cap St #1", neighborhood=hood, beds=2, baths=1)
    # pre-existing listing that will get a price drop in the flood
    ingest_listings(cfg, store, [L2(99, 4900)])
    flood = [L2(i, 3000 + i * 10) for i in range(12)] + [L2(99, 4700)]   # 12 new + 1 dup
    stats = ingest_listings(cfg, store, flood, new_limit=5)
    assert stats["new"] == 5                       # capped
    assert stats["dup"] == 1                       # dup not capped...
    row = [r for r in store.active() if r["address"].startswith("99 ")][0]
    assert row["price"] == 4700 and row["prev_price"] == 4900   # ...and still updated
    # the 5 kept are the CHEAPEST (best within same priority)
    prices = sorted(r["price"] for r in store.active() if r["address"] != "99 Cap St #1")
    assert prices == [3000, 3010, 3020, 3030, 3040]


def test_cap_is_per_search_bucket_and_bracket_seeds_beds(tmp_path):
    from rental_inbox.ingest import ingest_listings
    from rental_inbox.models import Listing
    cfg, _ = _cfg(tmp_path)                    # searches: one_two_br + studio
    store = Store(tmp_path / "s.db")
    def CL(i, st, price):                       # source-tagged, beds unknown
        return Listing(url="", source="craigslist", search_type=st, price=price,
                       address=f"{i} {st} St", neighborhood="Lenox Hill")
    flood = [CL(i, "one_two_br", 3500 + i) for i in range(8)] + \
            [CL(i, "studio", 2800 + i) for i in range(8)]
    stats = ingest_listings(cfg, store, flood, new_limit=5)
    assert stats["new"] == 10                  # 5 per bucket, not 5 total
    by = {}
    for r in store.active(): by[r["search_type"]] = by.get(r["search_type"], 0) + 1
    assert by == {"one_two_br": 5, "studio": 5}
    # studio search bracket is 0–0 -> beds seeded to 0
    assert all(r["beds"] == 0 for r in store.active() if r["search_type"] == "studio")


def test_geo_gates():
    from rental_inbox.geogates import GeoGates, outside_geo, outside_text
    from rental_inbox.models import Listing
    MN = GeoGates(frozenset({"1"}), bounds=(None, None, 40.80, None))
    def L3(addr, hood=""):
        return Listing(url="", source="zillow", search_type="", price=3000,
                       address=addr, neighborhood=hood)
    # text screen (Manhattan-only gate: Brooklyn text is out, Manhattan text is fine)
    assert outside_text(L3("142 N 6th St", "Williamsburg"), MN) is True
    assert outside_text(L3("50 Main St, Brooklyn, NY 11201"), MN) is True
    assert outside_text(L3("348 East 66th St, New York, NY 10065"), MN) is False
    assert outside_text(L3("77 Clinton St", "Lower East Side"), MN) is False
    # geo gate: BBL borough digit + latitude cutoff
    assert outside_geo("3012340020", 40.70, -73.95, MN) == "outside selected boroughs"  # Brooklyn BBL
    assert outside_geo("1014400031", 40.83, -73.95, MN) is not None                     # north of cutoff
    assert outside_geo("1014400031", 40.76, -73.95, MN) is None                         # fine
    assert outside_geo("", None, None, MN) is None                                      # unknown -> keep


def test_ingest_skips_outside_area_text(tmp_path):
    from rental_inbox.geogates import GeoGates
    from rental_inbox.ingest import ingest_listings
    from rental_inbox.models import Listing
    MN = GeoGates(frozenset({"1"}), bounds=None)
    cfg, _ = _cfg(tmp_path)
    store = Store(tmp_path / "s.db")
    rows = [Listing(url="", source="zillow", search_type="", price=3000,
                    address="1 Bedford Ave", neighborhood="Williamsburg", beds=1, baths=1),
            Listing(url="", source="zillow", search_type="", price=3000,
                    address="77 Clinton St", neighborhood="Lower East Side", beds=1, baths=1)]
    stats = ingest_listings(cfg, store, rows, gates=MN)
    assert stats["new"] == 1 and stats["skipped"] == 1
    assert store.active()[0]["address"] == "77 Clinton St"


def test_pull_stats_count_emails_read(tmp_path):
    cfg, imap = _cfg(tmp_path)
    store = Store(tmp_path / "d.db")
    stats = pull(cfg, imap, store, fetch=lambda im, password=None: [("streeteasy", FIXTURE)])
    assert stats["emails"] == 1
    stats = pull(cfg, imap, store, fetch=lambda im, password=None: [])
    assert stats["emails"] == 0 and stats["found"] == 0
