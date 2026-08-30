import pathlib
import shutil

import pytest
from fastapi.testclient import TestClient
from rental_inbox.hunt.models import Listing

from rental_inbox import web
from rental_inbox.store import Store

EXAMPLE = pathlib.Path(__file__).parents[1] / "config.example.toml"


@pytest.fixture
def client(tmp_path, monkeypatch):
    cfg = tmp_path / "config.toml"
    shutil.copy(EXAMPLE, cfg)
    monkeypatch.setenv("RENTAL_INBOX_CONFIG", str(cfg))
    monkeypatch.delenv("RENTAL_INBOX_IMAP_PASS", raising=False)
    store = Store(tmp_path / "data" / "listings.db")
    store.add(Listing(url="https://links.streeteasy.com/u/click?_e=X", source="streeteasy",
                      search_type="one_two_br", price=4000, address="348 East 66th Street #2A",
                      neighborhood="Lenox Hill", beds=2, baths=1), "high")
    web.LAST_CHECK.update(at=None, new=0, error=None)
    web.ANCHOR_CACHE.clear()
    # no live network in the suite: tests that exercise enrichment override these
    monkeypatch.setattr(web, "geocode_full", lambda a, **k: None)
    monkeypatch.setattr(web.building_mod, "lookup", lambda b, **k: None)
    monkeypatch.setattr(web.ingest_mod, "run_sources",
                        lambda cfg, store, enabled, fetchers=None, gates=None, sources_dir=None:
                            (web.ingest_mod.empty_stats(), []))
    monkeypatch.delenv("RENTAL_INBOX_RENTCAST_KEY", raising=False)
    monkeypatch.setattr(web, "detail_fetch", lambda url: None)
    # no live IMAP handshake in the suite: tests that exercise validation
    # failure override this to False
    monkeypatch.setattr(web, "imap_login_ok", lambda user, pw: True)
    return TestClient(web.app)


def test_index_serves_dashboard(client):
    r = client.get("/")
    assert r.status_code == 200 and "NYC Apartment Hunt" in r.text


def test_listings_endpoint(client):
    d = client.get("/api/listings").json()
    assert d["counts"] == {"high": 1, "medium": 0, "low": 0, "total": 1}
    assert d["listings"][0]["neighborhood"] == "Lenox Hill"
    assert [s["name"] for s in d["searches"]] == ["one_two_br", "studio"]


def test_pull_without_creds_returns_clean_400(client):
    r = client.post("/api/pull")
    assert r.status_code == 400 and "RENTAL_INBOX_IMAP_PASS" in r.json()["error"]


def _first_id(client):
    return client.get("/api/listings").json()["listings"][0]["id"]


def test_dismiss_removes_from_active(client):
    lid = _first_id(client)
    assert client.post(f"/api/listings/{lid}/dismiss").json()["status"] == "dead"
    assert client.get("/api/listings").json()["counts"]["total"] == 0


def test_save_and_unsave(client):
    lid = _first_id(client)
    client.post(f"/api/listings/{lid}/save")
    d = client.get("/api/listings").json()
    assert d["saved"] == 1 and d["listings"][0]["status"] == "saved"
    client.post(f"/api/listings/{lid}/unsave")
    assert client.get("/api/listings").json()["saved"] == 0


def test_unknown_action_404(client):
    lid = _first_id(client)
    assert client.post(f"/api/listings/{lid}/frobnicate").status_code == 404


def test_email_saved_nothing_to_send(client):
    assert client.post("/api/email-saved").status_code == 400  # none saved yet


def test_email_saved_without_creds(client, monkeypatch):
    monkeypatch.delenv("RENTAL_INBOX_IMAP_PASS", raising=False)
    lid = _first_id(client)
    client.post(f"/api/listings/{lid}/save")
    r = client.post("/api/email-saved")
    assert r.status_code == 400 and "RENTAL_INBOX_IMAP_PASS" in r.json()["error"]


def test_listings_exposes_email_to(client):
    assert client.get("/api/listings").json()["email_to"] == "you@gmail.com"


def test_listings_reports_unconfigured(client):
    d = client.get("/api/listings").json()
    assert d["configured"] is False and d["user"] == ""   # placeholder hidden


def test_setup_rejects_bad_input(client):
    assert client.post("/api/setup", json={"gmail": "nope", "app_password": "abcdefghijklmnop"}).status_code == 400
    assert client.post("/api/setup", json={"gmail": "a@b.com", "app_password": "short"}).status_code == 400


def test_settings_roundtrip(client, monkeypatch):
    import rental_inbox.web as web
    monkeypatch.setattr(web, "imap_login_ok", lambda user, pw: True)
    body = {"gmail": "friend@gmail.com", "app_password": "abcd efgh ijkl mnop",
            "email_to": "", "boroughs": ["manhattan", "brooklyn"], "bounds": None,
            "anchor": "", "no_fee_preferred": True, "move_in": "",
            "searches": [{"name": "s1", "max_price": 3000, "beds_min": 0,
                          "beds_max": 1, "baths_min": 1}],
            "new_per_check": 5, "check_every_minutes": 30}
    r = client.post("/api/settings", json=body)
    assert r.status_code == 200
    got = client.get("/api/settings").json()
    assert got["configured"] and got["boroughs"] == ["manhattan", "brooklyn"]
    assert got["searches"][0]["max_price"] == 3000


def test_settings_rejects_bad_search_rows(client):
    bad = {"gmail": "", "searches": [{"name": "x", "max_price": 0,
                                      "beds_min": 2, "beds_max": 1, "baths_min": 1}]}
    assert client.post("/api/settings", json=bad).status_code == 400


def test_settings_email_skippable(client):
    body = {"gmail": "", "app_password": "", "boroughs": ["queens"], "bounds": None,
            "searches": [{"name": "s", "max_price": 2500, "beds_min": 0,
                          "beds_max": 2, "baths_min": 1}]}
    assert client.post("/api/settings", json=body).status_code == 200


def test_settings_validates_imap_login(client, monkeypatch):
    import rental_inbox.web as web
    monkeypatch.setattr(web, "imap_login_ok", lambda user, pw: False)
    body = {"gmail": "x@gmail.com", "app_password": "abcdefghijklmnop",
            "searches": [{"name": "s", "max_price": 1000, "beds_min": 0,
                          "beds_max": 1, "baths_min": 1}]}
    r = client.post("/api/settings", json=body)
    assert r.status_code == 400 and "password" in r.json()["error"].lower()


def test_settings_preserves_passthrough_areas_sources(client):
    """areas/sources are wizard-invisible passthrough keys (Task 3) — a
    /api/settings POST that never mentions them must not wipe them out."""
    got = client.get("/api/settings").json()
    assert got["areas"]["tier1"]  # config.example.toml seeds these
    body = {"gmail": "", "searches": [{"name": "s", "max_price": 2500, "beds_min": 0,
                                       "beds_max": 2, "baths_min": 1}]}
    assert client.post("/api/settings", json=body).status_code == 200
    after = client.get("/api/settings").json()
    assert after["areas"] == got["areas"] and after["sources"] == got["sources"]


def test_settings_save_preserves_mailbox_and_since_days(client):
    """mailbox/since_days aren't wizard-exposed fields on the Settings model,
    but a save (or the legacy /api/setup shim) must not silently reset a
    custom mailbox (e.g. a Gmail label) or since_days back to INBOX/30."""
    import os
    import pathlib
    cfg_path = pathlib.Path(os.environ["RENTAL_INBOX_CONFIG"])
    text = cfg_path.read_text()
    text = text.replace('mailbox = "INBOX"', 'mailbox = "Apartments"')
    text = text.replace("since_days = 30", "since_days = 60")
    cfg_path.write_text(text)

    body = {"gmail": "", "searches": [{"name": "s", "max_price": 2500, "beds_min": 0,
                                       "beds_max": 2, "baths_min": 1}]}
    assert client.post("/api/settings", json=body).status_code == 200
    raw = cfg_path.read_text()
    assert 'mailbox = "Apartments"' in raw
    assert "since_days = 60" in raw


def test_settings_rejects_empty_boroughs(client):
    body = {"gmail": "", "boroughs": [],
            "searches": [{"name": "s", "max_price": 2500, "beds_min": 0,
                          "beds_max": 2, "baths_min": 1}]}
    r = client.post("/api/settings", json=body)
    assert r.status_code == 400 and "area" in r.json()["error"].lower()


def test_settings_shim_still_writes_config_and_env(client):
    """/api/setup is the legacy shim the Mac .app's cached frontend may still
    call — it must keep writing config.toml + .env correctly."""
    import os
    import pathlib
    r = client.post("/api/setup", json={"gmail": "friend@gmail.com",
                                        "app_password": "abcd efgh ijkl mnop",
                                        "email_to": ""})
    assert r.status_code == 200 and r.json()["email_to"] == "friend@gmail.com"
    cfg_path = pathlib.Path(os.environ["RENTAL_INBOX_CONFIG"])
    text = cfg_path.read_text()
    assert 'user = "friend@gmail.com"' in text and 'to = "friend@gmail.com"' in text
    env = (cfg_path.parent / ".env").read_text()
    assert "RENTAL_INBOX_IMAP_PASS=abcdefghijklmnop" in env   # spaces stripped
    d = client.get("/api/listings").json()
    assert d["configured"] is True and d["user"] == "friend@gmail.com"


def test_rate_and_note(client):
    lid = _first_id(client)
    assert client.post(f"/api/listings/{lid}/rate", json={"rating": "like"}).status_code == 200
    assert client.post(f"/api/listings/{lid}/note", json={"text": "bright"}).status_code == 200
    row = client.get("/api/listings").json()["listings"][0]
    assert row["rating"] == "like" and row["notes"] == "bright"
    assert client.post("/api/listings/99999/rate", json={"rating": "like"}).status_code == 404
    assert client.post(f"/api/listings/{lid}/rate", json={"rating": "bogus"}).status_code == 400


def test_deleted_and_restore(client):
    lid = _first_id(client)
    client.post(f"/api/listings/{lid}/dismiss")
    dl = client.get("/api/deleted").json()["listings"]
    assert len(dl) == 1 and dl[0]["id"] == lid and dl[0]["deleted_at"]
    assert client.post(f"/api/listings/{lid}/restore").json()["ok"] is True
    assert client.get("/api/deleted").json()["listings"] == []
    assert client.get("/api/listings").json()["counts"]["total"] == 1


def test_map_geocodes_and_caches(client, monkeypatch):
    import rental_inbox.web as web
    calls = {"n": 0}
    def fake_geo(addr, **k): calls["n"] += 1; return {"lat": 40.76, "lng": -73.96, "bbl": ""}
    monkeypatch.setattr(web, "geocode_full", fake_geo)
    d = client.get("/api/map").json()
    mapped = [l for l in d["listings"] if l["lat"] is not None]
    assert mapped and mapped[0]["lat"] == 40.76 and d["pending"] == 0
    assert calls["n"] == 1
    # second call: already cached — geocoder not called again
    client.get("/api/map")
    assert calls["n"] == 1


def test_map_marks_unmappable(client, monkeypatch):
    import rental_inbox.web as web
    monkeypatch.setattr(web, "geocode_full", lambda a, **k: None)
    d = client.get("/api/map").json()
    assert d["unmapped"] == 1 and d["pending"] == 0


def test_last_check_recorded_on_pull(client, monkeypatch):
    import rental_inbox.web as web
    monkeypatch.setenv("RENTAL_INBOX_IMAP_PASS", "pw")
    d = client.get("/api/listings").json()
    assert d["last_check"]["at"] is None and d["check_every_minutes"] == 30
    monkeypatch.setattr(web.ingest_mod, "pull", lambda cfg, imap, store, gates=None: {"new": 3, "found": 3,
        "dup": 0, "skipped": 0, "high": 1, "medium": 1, "low": 1})
    client.post("/api/pull")
    lc = client.get("/api/listings").json()["last_check"]
    assert lc["at"] is not None and lc["new"] == 3 and lc["error"] is None


def test_last_check_records_error(client, monkeypatch):
    import rental_inbox.web as web
    from rental_inbox.mail import MailError
    monkeypatch.setenv("RENTAL_INBOX_IMAP_PASS", "pw")
    def boom(cfg, imap, store, gates=None): raise MailError("login failed")
    monkeypatch.setattr(web.ingest_mod, "pull", boom)
    assert client.post("/api/pull").status_code == 400
    lc = client.get("/api/listings").json()["last_check"]
    assert lc["error"] and "login failed" in lc["error"]


def test_background_check_skips_mail_when_unconfigured(client, monkeypatch):
    import rental_inbox.web as web
    monkeypatch.delenv("RENTAL_INBOX_IMAP_PASS", raising=False)
    called = {"n": 0}
    monkeypatch.setattr(web.ingest_mod, "pull",
                        lambda *a, **k: called.__setitem__("n", called["n"] + 1))
    web._background_check()
    assert called["n"] == 0                      # mail skipped without creds
    assert web.LAST_CHECK["at"] is not None      # ...but the check still ran (sources)


def test_enrich_stores_coords_station_and_building(client, monkeypatch):
    import rental_inbox.web as web
    monkeypatch.setattr(web, "geocode_full",
                        lambda a, **k: {"lat": 40.7645, "lng": -73.9612, "bbl": "1014400031"})
    monkeypatch.setattr(web.building_mod, "lookup",
                        lambda bbl, **k: {"bldg_class": "D0", "floors": 13, "units": 80,
                                          "year_built": 1962})
    d = client.get("/api/map").json()          # map triggers enrich()
    row = d["listings"][0]
    assert row["bbl"] == "1014400031" and row["bldg_class"] == "D0"
    assert row["floors"] == 13 and row["year_built"] == 1962
    assert row["station_name"] and row["station_walk_min"] > 0
    # cached: neither service is called again
    monkeypatch.setattr(web, "geocode_full", lambda a, **k: (_ for _ in ()).throw(AssertionError))
    monkeypatch.setattr(web.building_mod, "lookup", lambda b, **k: (_ for _ in ()).throw(AssertionError))
    client.get("/api/map")


def test_anchor_setup_and_payload(client, monkeypatch):
    import rental_inbox.web as web
    monkeypatch.setattr(web, "geocode_full",
                        lambda a, **k: {"lat": 40.7527, "lng": -74.0007, "bbl": "",
                                        "label": "401 9 Avenue, New York, NY, USA"})
    r = client.post("/api/setup", json={"gmail": "a@gmail.com",
                                        "app_password": "abcdefghijklmnop",
                                        "anchor": "One Manhattan West"})
    assert r.status_code == 200
    d = client.get("/api/listings").json()
    assert d["anchor_text"] == "One Manhattan West"
    assert d["anchor"]["lat"] == 40.7527
    assert d["anchor"]["label"].startswith("401 9 Avenue")   # resolved label surfaced
    # anchor persisted into config
    import os, pathlib
    assert 'anchor = "One Manhattan West"' in pathlib.Path(os.environ["RENTAL_INBOX_CONFIG"]).read_text()


def test_enrich_backfills_rows_geocoded_before_v4(client, monkeypatch):
    import rental_inbox.web as web
    # simulate a v2-era row: coords cached, but no bbl/station/building
    _, _, store = web._ctx()
    rid = store.active()[0]["id"]
    store.db.execute("UPDATE listings SET lat=40.7645, lng=-73.9612, geocode_tried=1 "
                     "WHERE id=?", (rid,))
    store.db.commit()
    monkeypatch.setattr(web, "geocode_full",
                        lambda a, **k: {"lat": 40.7645, "lng": -73.9612,
                                        "bbl": "1014400031", "label": ""})
    monkeypatch.setattr(web.building_mod, "lookup",
                        lambda b, **k: {"bldg_class": "C7", "floors": 6, "units": 39,
                                        "year_built": 1930})
    web.enrich(store)
    row = store.active()[0]
    assert row["bbl"] == "1014400031" and row["bldg_class"] == "C7"
    assert row["station_name"] and row["station_walk_min"] > 0


def test_nickname_endpoint_and_archived_payload(client):
    lid = _first_id(client)
    assert client.post(f"/api/listings/{lid}/name", json={"text": "The bright one"}).status_code == 200
    d = client.get("/api/listings").json()
    assert d["listings"][0]["nickname"] == "The bright one"
    assert d["archived"] == []
    client.post(f"/api/listings/{lid}/dismiss")
    d = client.get("/api/listings").json()
    assert d["listings"] == [] and len(d["archived"]) == 1
    assert d["archived"][0]["nickname"] == "The bright one"
    assert client.post("/api/listings/99999/name", json={"text": "x"}).status_code == 404


def test_api_add_browser_pass(client):
    rows = [{"url": "https://streeteasy.com/x", "source": "streeteasy", "price": 4000,
             "address": "77 Clinton St #5R", "neighborhood": "Lower East Side",
             "beds": 2, "baths": 1},
            {"source": "zillow"}]                       # invalid: no price
    d = client.post("/api/add", json=rows).json()
    assert d["stats"]["new"] == 1 and d["invalid"] == 1
    lst = client.get("/api/listings").json()["listings"]
    assert any(l["address"] == "77 Clinton St #5R" and l["source"] == "streeteasy" for l in lst)


def test_full_check_merges_sources_and_survives_mail_failure(client, monkeypatch):
    import rental_inbox.web as web
    from rental_inbox.mail import MailError
    from rental_inbox.models import Listing
    def boom(cfg, imap, store, gates=None): raise MailError("login failed")
    monkeypatch.setattr(web.ingest_mod, "pull", boom)
    monkeypatch.setenv("RENTAL_INBOX_IMAP_PASS", "pw")   # configured -> mail attempted
    fake = [Listing(url="", source="craigslist", search_type="", price=3900,
                    address="200 Skillman Ave #1L", neighborhood="Lenox Hill", beds=2, baths=1)]
    monkeypatch.setattr(web.ingest_mod, "run_sources",
        lambda cfg, store, enabled, fetchers=None, gates=None, sources_dir=None:
            (web.ingest_mod.ingest_listings(cfg, store, fake, gates=gates), []))
    r = client.post("/api/pull")
    d = r.json()
    assert r.status_code == 200                          # sources delivered despite mail failure
    assert d["stats"]["new"] == 1 and "login failed" in d["mail_error"]


def test_full_check_threads_gates_into_ingest_time_screen(client, monkeypatch):
    """Regression for the geo-gates wiring: full_check must pass its GeoGates
    into run_sources (and from there into ingest_listings' text pre-screen),
    not rely solely on the post-geocode enforce_geo cleanup. Under Manhattan-only
    gates, a Brooklyn-neighborhood listing must be screened out AT INGEST TIME —
    it should never reach the store (unlike a listing that fails geocoding and
    would otherwise slip past enforce_geo's bbl/lat checks forever)."""
    import rental_inbox.web as web
    from rental_inbox.geogates import GeoGates
    from rental_inbox.models import Listing
    MN = GeoGates(frozenset({"1"}), bounds=None)
    monkeypatch.setattr(web, "_gates", lambda: MN)
    monkeypatch.delenv("RENTAL_INBOX_IMAP_PASS", raising=False)   # mail path skipped
    fake = [Listing(url="", source="craigslist", search_type="", price=3900,
                    address="1 Bedford Ave", neighborhood="Williamsburg, Brooklyn",
                    beds=2, baths=1)]
    # real (unmocked) ingest_listings, fed via the mocked source fetch — exercises
    # the actual geogates.outside_text() call, not a canned stats dict.
    monkeypatch.setattr(web.ingest_mod, "run_sources",
        lambda cfg, store, enabled, fetchers=None, gates=None, sources_dir=None:
            (web.ingest_mod.ingest_listings(cfg, store, fake, gates=gates), []))
    r = client.post("/api/pull")
    assert r.status_code == 200
    d = r.json()
    assert d["stats"]["skipped"] == 1 and d["stats"]["new"] == 0
    addrs = {l["address"] for l in client.get("/api/listings").json()["listings"]}
    assert "1 Bedford Ave" not in addrs


def test_enrich_details_fills_and_refiles(client, monkeypatch):
    import rental_inbox.web as web
    from rental_inbox.models import Listing
    cfg, _, store = web._ctx()
    # two capped-in craigslist rows with unknown beds
    from rental_inbox.ingest import ingest_listings
    rows = [Listing(url=f"https://www.craigslist.org/view/{i}", source="craigslist",
                    search_type="one_two_br", price=3500, address=f"{i} Detail St",
                    neighborhood="Lenox Hill") for i in (1, 2)]
    ingest_listings(cfg, store, rows)
    monkeypatch.setattr(web, "detail_fetch", lambda url:
        {"beds": 1.0, "baths": 1.0, "available_date": "2026-08-01"} if url.endswith("/1")
        else {"beds": 3.0, "baths": 1.0, "available_date": ""})   # 3BR matches nothing
    monkeypatch.setattr(web.time, "sleep", lambda s: None) if hasattr(web, "time") else None
    import time as _t
    monkeypatch.setattr(_t, "sleep", lambda s: None)
    web.enrich_details(cfg, store)
    active = [r for r in store.active() if "Detail St" in r["address"]]
    assert len(active) == 1
    assert active[0]["beds"] == 1.0 and active[0]["available_date"] == "2026-08-01"
    archived = [r for r in store.deleted() if "Detail St" in r["address"]]
    assert len(archived) == 1 and archived[0]["beds"] == 3.0   # disqualified -> archived


def test_enforce_geo_archives_offenders(client):
    import rental_inbox.web as web
    from rental_inbox.geogates import GeoGates
    MN_GATES = GeoGates(frozenset({"1"}), bounds=(None, None, 40.80, None))
    _, _, store = web._ctx()
    # simulate enriched rows: one Brooklyn BBL, one north of cutoff, one fine
    ids = {}
    for addr, bbl, lat in [("1 Brooklyn Way", "3001230045", 40.71),
                           ("68 Bradhurst Ave", "1021230045", 40.824),
                           ("348 East 66th Street #2A", "1014400031", 40.764)]:
        row = [r for r in store.active() if r["address"] == addr]
        if not row:
            from rental_inbox.models import Listing
            store.add(Listing(url="", source="zillow", search_type="2br_2ba", price=4500,
                              address=addr, neighborhood="X", beds=2, baths=2), "medium")
        rid = [r for r in store.active() if r["address"] == addr][0]["id"]
        store.set_coords(rid, lat, -73.95, bbl=bbl)
        ids[addr] = rid
    n = web.enforce_geo(store, MN_GATES)
    assert n == 2
    actives = {r["address"] for r in store.active()}
    assert "348 East 66th Street #2A" in actives
    assert "1 Brooklyn Way" not in actives and "68 Bradhurst Ave" not in actives
    deleted = {r["address"] for r in store.deleted()}
    assert {"1 Brooklyn Way", "68 Bradhurst Ave"} <= deleted


def test_pull_reports_emails_read_and_account(client, monkeypatch):
    import rental_inbox.web as web
    monkeypatch.setenv("RENTAL_INBOX_IMAP_PASS", "pw")
    monkeypatch.setattr(web.ingest_mod, "pull",
                        lambda cfg, imap, store, gates=None: dict(
                            web.ingest_mod.empty_stats(), emails=7, found=3, new=2))
    d = client.post("/api/pull").json()
    assert d["stats"]["emails"] == 7
    assert d["user"]        # the account whose inbox was searched


def test_jc_fallback_accepts_only_in_box(monkeypatch):
    row = {"address": "340 Newark Ave", "neighborhood": "Jersey City"}
    monkeypatch.setattr(web, "census_geocode",
                        lambda a: {"lat": 40.7229, "lng": -74.0466, "bbl": "", "label": ""})
    assert web._jc_fallback(row)["lat"] == 40.7229
    # a census hit OUTSIDE the JC sanity box is rejected (wrong Newark Ave)
    monkeypatch.setattr(web, "census_geocode",
                        lambda a: {"lat": 39.95, "lng": -75.16, "bbl": "", "label": ""})
    assert web._jc_fallback(row) is None


def test_jc_fallback_ignores_non_jc_rows(monkeypatch):
    called = []
    monkeypatch.setattr(web, "census_geocode", lambda a: called.append(a))
    assert web._jc_fallback({"address": "200 W 38 St", "neighborhood": "Hell's Kitchen"}) is None
    assert called == []           # census never contacted for NYC-looking rows


def test_jc_fallback_appends_city_suffix(monkeypatch):
    seen = {}
    def fake(addr):
        seen["addr"] = addr
        return {"lat": 40.7229, "lng": -74.0466, "bbl": "", "label": ""}
    monkeypatch.setattr(web, "census_geocode", fake)
    web._jc_fallback({"address": "340 Newark Ave", "neighborhood": "Jersey City"})
    assert seen["addr"].endswith(", Jersey City, NJ")


# The three tests above only unit-test _jc_fallback() in isolation -- none of
# them go through enrich() itself, so none pin the "J" gate at enrich()'s own
# fallback call site. These three call web.enrich(store, gates=...) directly
# (real Store, real function) so a regression in that gate -- or its removal --
# fails a test instead of shipping silently.

def test_enrich_gates_with_j_triggers_jc_fallback(client, monkeypatch):
    """With "J" selected and a JC-shaped row, a GeoSearch miss must fall
    through to the census fallback: coords land, bbl stays "", and the
    building lookup is marked tried (no tax lot to look up)."""
    import rental_inbox.web as web
    from rental_inbox.geogates import GeoGates
    from rental_inbox.models import Listing
    _, _, store = web._ctx()
    store.add(Listing(url="", source="craigslist", search_type="", price=2500,
                      address="340 Newark Ave", neighborhood="Jersey City",
                      beds=1, baths=1), "high")
    rid = [r for r in store.needs_geocode() if r["address"] == "340 Newark Ave"][0]["id"]
    monkeypatch.setattr(web, "geocode_full", lambda a, **k: None)   # GeoSearch misses
    calls = []
    def fake_census(a):
        calls.append(a)
        return {"lat": 40.7229, "lng": -74.0466, "bbl": "", "label": ""}
    monkeypatch.setattr(web, "census_geocode", fake_census)

    web.enrich(store, gates=GeoGates(frozenset({"1", "J"}), None))

    row = [r for r in store.active() if r["id"] == rid][0]
    assert calls == ["340 Newark Ave, Jersey City, NJ"]   # census WAS contacted
    assert row["lat"] == 40.7229 and row["lng"] == -74.0466
    assert row["bbl"] == "" and row["building_tried"] == 1


def test_enrich_gates_none_never_triggers_jc_fallback(client, monkeypatch):
    """gates=None (enrich()'s default, e.g. an unthreaded caller) must leave
    the fallback fully inert even for a textbook JC row with a GeoSearch
    miss -- census is never contacted, and the row is marked failed exactly
    as it always was before this feature existed (never dropped)."""
    import rental_inbox.web as web
    from rental_inbox.models import Listing
    _, _, store = web._ctx()
    store.add(Listing(url="", source="craigslist", search_type="", price=2500,
                      address="10 Grove St", neighborhood="Jersey City",
                      beds=1, baths=1), "high")
    rid = [r for r in store.needs_geocode() if r["address"] == "10 Grove St"][0]["id"]
    monkeypatch.setattr(web, "geocode_full", lambda a, **k: None)
    calls = []
    monkeypatch.setattr(web, "census_geocode", lambda a: calls.append(a))

    web.enrich(store)   # gates defaults to None

    row = [r for r in store.active() if r["id"] == rid][0]
    assert calls == []                                   # census never contacted
    assert row["lat"] is None and row["geocode_tried"] == 1
    assert row["id"] == rid                               # marked failed, never dropped


def test_enrich_gates_without_j_never_triggers_jc_fallback(client, monkeypatch):
    """A gates object that simply doesn't include "J" (NYC boroughs only --
    the default before a user opts into Jersey City) must also leave the
    fallback inert for a JC row."""
    import rental_inbox.web as web
    from rental_inbox.geogates import GeoGates
    from rental_inbox.models import Listing
    _, _, store = web._ctx()
    store.add(Listing(url="", source="craigslist", search_type="", price=2500,
                      address="50 Erie St", neighborhood="Jersey City",
                      beds=1, baths=1), "high")
    rid = [r for r in store.needs_geocode() if r["address"] == "50 Erie St"][0]["id"]
    monkeypatch.setattr(web, "geocode_full", lambda a, **k: None)
    calls = []
    monkeypatch.setattr(web, "census_geocode", lambda a: calls.append(a))

    web.enrich(store, gates=GeoGates(frozenset({"1", "2", "3", "4", "5"}), None))

    row = [r for r in store.active() if r["id"] == rid][0]
    assert calls == []
    assert row["lat"] is None and row["geocode_tried"] == 1


def test_enrich_jc_row_never_calls_geosearch(monkeypatch, tmp_path):
    """A JC row on a street name that ALSO exists in NYC (Newark Ave, Staten
    Island) must never be handed to GeoSearch -- that NYC-only service has a
    real fuzzy match there, and a wrong-borough hit would poison coords/BBL.
    Isolated store (not the `client` fixture) so the only row present is the
    JC one -- the fixture's pre-seeded NYC row is not JC-ish and would still
    legitimately reach geocode_full, which would make a strict
    `geosearch_calls == []` assertion meaningless."""
    from rental_inbox.geogates import GeoGates
    from rental_inbox.models import Listing
    store = Store(tmp_path / "listings.db")
    store.add(Listing(url="", source="zillow", search_type="", price=2600,
                      address="340 Newark Ave", neighborhood="Jersey City",
                      beds=1, baths=1), "high")
    rid = [r for r in store.needs_geocode() if r["address"] == "340 Newark Ave"][0]["id"]
    geosearch_calls = []
    monkeypatch.setattr(web, "geocode_full", lambda a, **k: geosearch_calls.append(a) or None)
    monkeypatch.setattr(web, "census_geocode",
                        lambda a: {"lat": 40.7229, "lng": -74.0466, "bbl": "", "label": ""})

    web.enrich(store, gates=GeoGates(frozenset({"J"}), None))

    assert geosearch_calls == []          # GeoSearch never consulted for the JC row
    row = [r for r in store.active() if r["id"] == rid][0]
    assert row["lat"] == 40.7229          # census answer written
