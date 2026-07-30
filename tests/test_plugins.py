import pathlib
import shutil
import textwrap

from rental_inbox.plugins import discover

EXAMPLE = pathlib.Path(__file__).parents[1] / "config.example.toml"


def _write(dirp, name, body):
    (dirp / name).write_text(textwrap.dedent(body))


def _cfg(tmp_path):
    from rental_inbox.config import load
    p = tmp_path / "config.toml"
    shutil.copy(EXAMPLE, p)
    return load(p)


def test_discover_loads_fetch_and_names(tmp_path):
    _write(tmp_path, "mysite.py", """
        SOURCE = "my-site"
        def fetch(search): return []
    """)
    _write(tmp_path, "other.py", "def fetch(search): return []")
    _write(tmp_path, "_template.py", "def fetch(search): return []")   # skipped
    _write(tmp_path, "broken.py", "def nothing(): pass")               # no fetch -> skipped
    found = dict(discover(tmp_path))
    assert set(found) == {"my-site", "other"}
    assert found["other"](None) == []


def test_discover_missing_dir_is_empty(tmp_path):
    assert discover(tmp_path / "nope") == []


def test_discover_skips_plugin_with_import_error(tmp_path):
    _write(tmp_path, "broken_import.py", "import this_module_does_not_exist\n")
    _write(tmp_path, "fine.py", "def fetch(search): return []")
    found = dict(discover(tmp_path))
    assert set(found) == {"fine"}


def test_crashing_plugin_isolated(tmp_path):
    _write(tmp_path, "boom.py", "def fetch(search): raise RuntimeError('x')")
    from rental_inbox import ingest
    from rental_inbox.store import Store
    # config lives in its own subdir so config.toml doesn't collide with boom.py above
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    cfg, _ = _cfg(cfg_dir)
    store = Store(tmp_path / "s.db")
    stats, errors = ingest.run_sources(
        cfg, store, {"craigslist": False, "rentcast": False, "new_per_check": 0},
        fetchers={}, sources_dir=tmp_path)
    assert stats["found"] == 0
    assert errors == ["boom"]


def test_plugin_rows_pass_through_new_per_check_cap(tmp_path):
    from rental_inbox import ingest
    from rental_inbox.store import Store
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    cfg, _ = _cfg(cfg_dir)
    store = Store(tmp_path / "s.db")
    sources_dir = tmp_path / "sources"
    sources_dir.mkdir()
    _write(sources_dir, "flood.py", """
        from rental_inbox.models import Listing

        def fetch(search):
            return [
                Listing(url="", source="flood", search_type="", price=3500 + i,
                        address=f"{i} Cap St #1", neighborhood="Lenox Hill",
                        beds=2, baths=1)
                for i in range(12)
            ]
    """)
    stats, errors = ingest.run_sources(
        cfg, store, {"craigslist": False, "rentcast": False, "new_per_check": 5},
        fetchers={}, sources_dir=sources_dir)
    assert errors == []
    assert stats["new"] == 5   # capped, best (cheapest) 5 kept per search bucket


def test_plugin_rows_are_geo_gated(tmp_path):
    from rental_inbox import ingest
    from rental_inbox.geogates import GeoGates
    from rental_inbox.store import Store
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    cfg, _ = _cfg(cfg_dir)
    store = Store(tmp_path / "s.db")
    sources_dir = tmp_path / "sources"
    sources_dir.mkdir()
    _write(sources_dir, "outofarea.py", """
        from rental_inbox.models import Listing

        def fetch(search):
            return [Listing(url="", source="outofarea", search_type="", price=3500,
                            address="142 N 6th St", neighborhood="Williamsburg",
                            beds=2, baths=1)]
    """)
    manhattan_only = GeoGates(frozenset({"1"}), bounds=None)
    stats, errors = ingest.run_sources(
        cfg, store, {"craigslist": False, "rentcast": False, "new_per_check": 0},
        fetchers={}, sources_dir=sources_dir, gates=manhattan_only)
    assert errors == []
    # fetch(search) runs once per [[search]] block (2, in config.example.toml);
    # both rows are outside the Manhattan-only gate -> none stored
    assert stats["found"] == 2
    assert stats["new"] == 0
    assert stats["skipped"] == 2
