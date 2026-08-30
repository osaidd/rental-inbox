import pathlib
import shutil

import pytest
from fastapi.testclient import TestClient

from rental_inbox import demo, web
from rental_inbox.demo import seed
from rental_inbox.store import Store

EXAMPLE = pathlib.Path(__file__).parents[1] / "config.example.toml"


@pytest.fixture
def client(tmp_path, monkeypatch):
    cfg = tmp_path / "config.toml"
    shutil.copy(EXAMPLE, cfg)
    monkeypatch.setenv("RENTAL_INBOX_CONFIG", str(cfg))
    monkeypatch.delenv("RENTAL_INBOX_IMAP_PASS", raising=False)
    web.LAST_CHECK.update(at=None, new=0, error=None)
    web.ANCHOR_CACHE.clear()
    monkeypatch.setattr(web, "geocode_full", lambda a, **k: None)
    monkeypatch.setattr(web.building_mod, "lookup", lambda b, **k: None)
    monkeypatch.setattr(web.ingest_mod, "run_sources",
                        lambda cfg, store, enabled, fetchers=None, gates=None, sources_dir=None:
                            (web.ingest_mod.empty_stats(), []))
    monkeypatch.delenv("RENTAL_INBOX_RENTCAST_KEY", raising=False)
    monkeypatch.setattr(web, "detail_fetch", lambda url: None)
    monkeypatch.setattr(web, "imap_login_ok", lambda user, pw: True)
    return TestClient(web.app)


def test_demo_includes_jersey_city():
    hoods = {row["neighborhood"] for row in demo.LISTINGS}
    assert "Jersey City" in hoods


def test_seed_realistic_and_idempotent(tmp_path):
    store = Store(tmp_path / "l.db")
    n = seed(store)
    assert 30 <= n <= 50
    rows = store.active()
    assert all(r["lat"] and r["price"] and r["address"] for r in rows)
    assert {r["source"] for r in rows} >= {"streeteasy", "zillow", "craigslist"}
    assert seed(store) == 0          # second run adds nothing (dedupe by address)


def test_seed_has_price_drops_and_saved(tmp_path):
    store = Store(tmp_path / "l.db")
    seed(store)
    rows = store.active()
    assert any(r["prev_price"] for r in rows)
    assert sum(1 for r in rows if r["status"] == "saved") == 3


def test_reseed_does_not_corrupt_price_drops(tmp_path):
    """The demo home is a FIXED tempdir path, so its DB persists across
    `serve --demo` restarts — seed() must run again on every restart and be a
    true no-op at the data level, not just in row count. Regression for a bug
    where reseeding a drop row flipped price/prev_price (the drop became a
    fabricated increase)."""
    store = Store(tmp_path / "l.db")
    seed(store)
    before = {r["address"]: (r["price"], r["prev_price"]) for r in store.active()
              if r["prev_price"]}
    assert before   # sanity: there are drop rows to check
    assert seed(store) == 0
    after = {r["address"]: (r["price"], r["prev_price"]) for r in store.active()
             if r["prev_price"]}
    assert after == before
    assert all(price < prev for price, prev in after.values())


def test_demo_env_disables_mail_and_loop(client, monkeypatch):
    monkeypatch.setenv("RENTAL_INBOX_DEMO", "1")
    d = client.get("/api/listings").json()
    assert d["demo"] is True


def test_no_demo_env_means_not_demo(client):
    d = client.get("/api/listings").json()
    assert d["demo"] is False


def test_pull_disabled_in_demo_mode(client, monkeypatch):
    monkeypatch.setenv("RENTAL_INBOX_DEMO", "1")
    r = client.post("/api/pull")
    assert r.status_code == 400
    assert "demo" in r.json()["error"].lower()
