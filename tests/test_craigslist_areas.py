"""Craigslist must honor the boroughs the user actually selected (GAP 2) —
today it hardcodes Manhattan (`mnh`) regardless of config. No live network."""
import pathlib
import shutil

from rental_inbox.hunt import craigslist
from rental_inbox.hunt.config import Config, Search
from rental_inbox import config as config_mod
from rental_inbox import geogates
from rental_inbox import ingest
from rental_inbox.store import Store

EXAMPLE = pathlib.Path(__file__).parents[1] / "config.example.toml"

ONE_RESULT_HTML = """
<li class="cl-static-search-result" data-pid="1" title="1 Test St">
<a href="https://newyork.craigslist.org/apa/1.html">
<span class="price">$2500</span>
<span class="location"> Test Loc </span>
</a>
</li>
"""


def _cfg(tmp_path):
    p = tmp_path / "config.toml"
    shutil.copy(EXAMPLE, p)
    return config_mod.load(p)


def _hunt_cfg():
    return Config(searches=[Search(name="s1", max_price=5000, beds_min=1, beds_max=2)])


# --- craigslist.fetch(areas=...) ---

def test_fetch_default_areas_is_manhattan_only():
    urls = []
    craigslist.fetch(_hunt_cfg(), get=lambda u: urls.append(u) or "", sleep=lambda: None)
    assert len(urls) == 1
    assert "/search/mnh/apa" in urls[0]


def test_fetch_hits_every_given_area_and_merges_results():
    urls = []
    sleeps = []
    out = craigslist.fetch(_hunt_cfg(), get=lambda u: urls.append(u) or ONE_RESULT_HTML,
                           sleep=lambda: sleeps.append(1), areas=("mnh", "brk"))
    assert len(urls) == 2
    assert "/search/mnh/apa" in urls[0]
    assert "/search/brk/apa" in urls[1]
    assert len(sleeps) == 2          # polite sleep after every request, not just once
    assert len(out) == 2             # one match per area, merged


def test_fetch_areas_apply_per_search():
    cfg = Config(searches=[
        Search(name="s1", max_price=5000, beds_min=1, beds_max=2),
        Search(name="s2", max_price=6000, beds_min=2, beds_max=3),
    ])
    urls = []
    craigslist.fetch(cfg, get=lambda u: urls.append(u) or "", sleep=lambda: None,
                     areas=("mnh", "brk"))
    assert len(urls) == 4   # 2 searches x 2 areas


# --- ingest.run_sources wiring: areas come from the gates it already receives ---

def test_run_sources_no_gates_keeps_legacy_manhattan_only(tmp_path):
    cfg, _ = _cfg(tmp_path)
    store = Store(tmp_path / "s.db")
    captured = {}

    def fake_fetch(hunt_cfg, **kwargs):
        captured.update(kwargs)
        return []

    import rental_inbox.hunt.craigslist as craigslist_mod
    orig = craigslist_mod.fetch
    craigslist_mod.fetch = fake_fetch
    try:
        ingest.run_sources(cfg, store, {"craigslist": True, "new_per_check": 0}, gates=None)
    finally:
        craigslist_mod.fetch = orig
    assert captured.get("areas") == ("mnh",)


def test_run_sources_brooklyn_only_gates_requests_brk_only(tmp_path):
    cfg, _ = _cfg(tmp_path)
    store = Store(tmp_path / "s.db")
    gates = geogates.GeoGates(frozenset({"3"}), None)   # 3 = brooklyn
    captured = {}

    def fake_fetch(hunt_cfg, **kwargs):
        captured.update(kwargs)
        return []

    import rental_inbox.hunt.craigslist as craigslist_mod
    orig = craigslist_mod.fetch
    craigslist_mod.fetch = fake_fetch
    try:
        ingest.run_sources(cfg, store, {"craigslist": True, "new_per_check": 0}, gates=gates)
    finally:
        craigslist_mod.fetch = orig
    assert captured.get("areas") == ("brk",)


def test_run_sources_multi_borough_gates_requests_each_in_borough_order(tmp_path):
    cfg, _ = _cfg(tmp_path)
    store = Store(tmp_path / "s.db")
    gates = geogates.GeoGates(frozenset({"3", "1"}), None)   # brooklyn + manhattan
    captured = {}

    def fake_fetch(hunt_cfg, **kwargs):
        captured.update(kwargs)
        return []

    import rental_inbox.hunt.craigslist as craigslist_mod
    orig = craigslist_mod.fetch
    craigslist_mod.fetch = fake_fetch
    try:
        ingest.run_sources(cfg, store, {"craigslist": True, "new_per_check": 0}, gates=gates)
    finally:
        craigslist_mod.fetch = orig
    assert captured.get("areas") == ("mnh", "brk")
