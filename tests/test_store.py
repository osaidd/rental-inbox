from rental_inbox.hunt.models import Listing

from rental_inbox.store import Store, content_key


def L(**kw):
    base = dict(url="", source="streeteasy", search_type="one_two_br", price=4000,
                address="348 East 66th Street #2A", neighborhood="Lenox Hill")
    base.update(kw)
    return Listing(**base)


def test_dedupe_on_address_not_url(tmp_path):
    s = Store(tmp_path / "s.db")
    # same apartment, two different alert emails => different tracker URLs
    assert s.add(L(url="https://links.streeteasy.com/u/click?_e=AAA"), "high") is True
    assert s.add(L(url="https://links.streeteasy.com/u/click?_e=BBB"), "high") is False
    assert s.counts() == {"high": 1, "medium": 0, "low": 0, "total": 1}


def test_address_normalized_for_key():
    assert content_key(L(address="348 East 66th Street #2A")) == \
        content_key(L(address="  348 East 66th Street   #2A  "))


def test_active_and_counts(tmp_path):
    s = Store(tmp_path / "s.db")
    s.add(L(address="A St #1"), "high")
    s.add(L(address="B St #2", price=3000), "low")
    rows = s.active()
    assert len(rows) == 2
    assert s.counts() == {"high": 1, "medium": 0, "low": 1, "total": 2}


def test_set_status_and_saved(tmp_path):
    s = Store(tmp_path / "s.db")
    s.add(L(address="A St #1"), "high")
    s.add(L(address="B St #2", price=3000), "low")
    rows = s.active()
    a_id = next(r["id"] for r in rows if r["address"] == "A St #1")
    assert s.set_status(a_id, "saved") is True
    assert [r["address"] for r in s.saved()] == ["A St #1"]
    b_id = next(r["id"] for r in rows if r["address"] == "B St #2")
    assert s.set_status(b_id, "dead") is True
    assert {r["address"] for r in s.active()} == {"A St #1"}   # dead drops out
    assert s.set_status(9999, "dead") is False                 # missing id


def test_migration_adds_columns_to_existing_db(tmp_path):
    import sqlite3
    p = tmp_path / "old.db"
    con = sqlite3.connect(p)
    con.executescript("CREATE TABLE listings (id INTEGER PRIMARY KEY, dedupe_key TEXT UNIQUE,"
                      "url TEXT, source TEXT NOT NULL, search_type TEXT NOT NULL, price INTEGER NOT NULL,"
                      "address TEXT, neighborhood TEXT, beds REAL, baths REAL, no_fee INTEGER DEFAULT 0,"
                      "available_date TEXT, posted_date TEXT, priority TEXT NOT NULL DEFAULT 'low',"
                      "status TEXT NOT NULL DEFAULT 'new', first_seen TEXT DEFAULT (datetime('now')));")
    con.commit(); con.close()
    s = Store(p)
    cols = {r[1] for r in s.db.execute("PRAGMA table_info(listings)")}
    for c in ("is_new","notes","rating","broker","image_url","open_house",
              "update_label","lat","lng","geocode_tried","deleted_at"):
        assert c in cols


def test_new_flag_and_note_rating_restore(tmp_path):
    s = Store(tmp_path / "s.db")
    s.clear_new()
    assert s.add(L(address="A St #1"), "high") is True
    rid = s.active()[0]["id"]
    assert s.active()[0]["is_new"] == 1
    s.clear_new()
    assert s.active()[0]["is_new"] == 0
    s.set_note(rid, "love the light"); s.set_rating(rid, "like")
    row = s.active()[0]
    assert row["notes"] == "love the light" and row["rating"] == "like"
    s.set_status(rid, "dead"); s.mark_deleted(rid)
    assert len(s.deleted()) == 1
    assert s.restore(rid) is True
    assert s.active()[0]["status"] == "new" and s.deleted() == []


def test_geocode_helpers(tmp_path):
    s = Store(tmp_path / "s.db")
    s.add(L(address="5 Main St #2"), "low")
    rid = s.active()[0]["id"]
    assert len(s.needs_geocode()) == 1
    s.set_coords(rid, 40.7, -73.9)
    assert s.needs_geocode() == []
    assert s.active()[0]["lat"] == 40.7


def test_dup_backfills_missing_enrichment(tmp_path):
    s = Store(tmp_path / "s.db")
    bare = L(address="348 E 66 St #2A")                     # old-parser row: no extras
    assert s.add(bare, "high") is True
    rich = L(address="348 E 66 St #2A")
    rich.broker = "Michael Fine"; rich.image_url = "https://p.z.com/x.png"
    rich.open_house = True; rich.update_label = "Price Drop"
    assert s.add(rich, "high") is False                     # dup — but enriches
    row = s.active()[0]
    assert row["image_url"] == "https://p.z.com/x.png" and row["broker"] == "Michael Fine"
    assert row["open_house"] == 1 and row["update_label"] == "Price Drop"
    # existing non-empty values are NOT overwritten
    other = L(address="348 E 66 St #2A"); other.broker = "Someone Else"
    s.add(other, "high")
    assert s.active()[0]["broker"] == "Michael Fine"


def test_v4_building_and_station_helpers(tmp_path):
    s = Store(tmp_path / "s.db")
    s.add(L(address="348 E 66 St #2A"), "high")
    rid = s.active()[0]["id"]
    s.set_coords(rid, 40.76, -73.96, bbl="1014400031")
    assert s.active()[0]["bbl"] == "1014400031"
    assert len(s.needs_building()) == 1
    s.set_building(rid, {"bldg_class": "C7", "floors": 6, "units": 39, "year_built": 1930})
    row = s.active()[0]
    assert row["bldg_class"] == "C7" and row["floors"] == 6 and row["year_built"] == 1930
    assert s.needs_building() == []
    s.set_station(rid, "68 St-Hunter College", "6", 4.2)
    row = s.active()[0]
    assert row["station_name"].startswith("68 St") and row["station_walk_min"] == 4.2
    # building lookup that fails still marks tried
    s.add(L(address="1 Other St"), "low")
    rid2 = [r for r in s.active() if r["address"] == "1 Other St"][0]["id"]
    s.set_coords(rid2, 40.7, -73.9, bbl="999")
    s.set_building(rid2, None)
    assert s.needs_building() == []


def test_reseen_listing_bumps_last_seen_only_when_price_same(tmp_path):
    s = Store(tmp_path / "s.db")
    s.add(L(address="9 Pine St #1", price=3000), "medium")
    s.db.execute("UPDATE listings SET last_seen='2026-06-01 00:00:00'")
    s.db.commit()
    assert s.add(L(address="9 Pine St #1", price=3000), "medium") is False
    row = s.active()[0]
    assert row["last_seen"] != "2026-06-01 00:00:00"      # bumped
    assert row["prev_price"] is None and row["price"] == 3000


def test_price_drop_recorded_and_priority_rescored(tmp_path):
    s = Store(tmp_path / "s.db")
    s.add(L(address="9 Pine St #1", price=3000), "medium")
    s.add(L(address="9 Pine St #1", price=2800), "high")   # drop, re-scored
    row = s.active()[0]
    assert row["price"] == 2800 and row["prev_price"] == 3000
    assert row["price_changed_at"] and row["priority"] == "high"
    # user state survives a later price hike
    s.set_status(row["id"], "saved"); s.set_note(row["id"], "keeper")
    s.add(L(address="9 Pine St #1", price=2900), "medium")
    row = s.active()[0]
    assert row["price"] == 2900 and row["prev_price"] == 2800
    assert row["status"] == "saved" and row["notes"] == "keeper"


def test_migration_backfills_last_seen(tmp_path):
    import sqlite3
    p = tmp_path / "old.db"
    con = sqlite3.connect(p)
    con.executescript("CREATE TABLE listings (id INTEGER PRIMARY KEY, dedupe_key TEXT UNIQUE,"
                      "url TEXT, source TEXT NOT NULL, search_type TEXT NOT NULL, price INTEGER NOT NULL,"
                      "address TEXT, neighborhood TEXT, beds REAL, baths REAL, no_fee INTEGER DEFAULT 0,"
                      "available_date TEXT, posted_date TEXT, priority TEXT NOT NULL DEFAULT 'low',"
                      "status TEXT NOT NULL DEFAULT 'new', first_seen TEXT DEFAULT '2026-07-01 09:00:00');"
                      "INSERT INTO listings (dedupe_key, source, search_type, price)"
                      " VALUES ('k1', 'streeteasy', '', 3000);")
    con.commit(); con.close()
    s = Store(p)
    assert s.active()[0]["last_seen"] == "2026-07-01 09:00:00"
