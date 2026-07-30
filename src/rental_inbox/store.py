"""SQLite store for parsed listings. Dedupe keys off the address (email links are
per-send tracker tokens, so URL-dedupe would double-count the same apartment)."""
import hashlib
import re
import sqlite3
from pathlib import Path

from .models import Listing

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
  id INTEGER PRIMARY KEY,
  dedupe_key TEXT NOT NULL UNIQUE,
  url TEXT, source TEXT NOT NULL, search_type TEXT NOT NULL,
  price INTEGER NOT NULL, address TEXT, neighborhood TEXT,
  beds REAL, baths REAL, no_fee INTEGER NOT NULL DEFAULT 0,
  available_date TEXT, posted_date TEXT,
  priority TEXT NOT NULL CHECK (priority IN ('high','medium','low')),
  status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new','saved','dead')),
  first_seen TEXT NOT NULL DEFAULT (datetime('now')),
  is_new INTEGER NOT NULL DEFAULT 0,
  notes TEXT, rating TEXT,
  broker TEXT, image_url TEXT, open_house INTEGER NOT NULL DEFAULT 0, update_label TEXT,
  lat REAL, lng REAL, geocode_tried INTEGER NOT NULL DEFAULT 0,
  deleted_at TEXT,
  nickname TEXT
);
"""

# Columns added to pre-v2 databases (idempotent ALTER on open).
MIGRATION_COLUMNS = {
    "is_new": "INTEGER NOT NULL DEFAULT 0", "notes": "TEXT", "rating": "TEXT",
    "broker": "TEXT", "image_url": "TEXT",
    "open_house": "INTEGER NOT NULL DEFAULT 0", "update_label": "TEXT",
    "lat": "REAL", "lng": "REAL", "geocode_tried": "INTEGER NOT NULL DEFAULT 0",
    "deleted_at": "TEXT",
    # v4: building facts (PLUTO) + nearest subway
    "bbl": "TEXT", "bldg_class": "TEXT", "floors": "INTEGER", "units": "INTEGER",
    "year_built": "INTEGER", "building_tried": "INTEGER NOT NULL DEFAULT 0",
    "station_name": "TEXT", "station_lines": "TEXT", "station_walk_min": "REAL",
    # v5 (design handoff): user-editable nickname shown as the listing title
    "nickname": "TEXT",
    # v6: live-data tracking — price movement + when the listing was last re-seen
    "prev_price": "INTEGER", "price_changed_at": "TEXT", "last_seen": "TEXT",
    # v6.1: craigslist detail-page enrichment (beds/baths/availability)
    "detail_tried": "INTEGER NOT NULL DEFAULT 0",
}


def content_key(l: Listing) -> str:
    addr = re.sub(r'\s+', ' ', (l.address or '')).strip().lower()
    basis = addr or (l.url or '')
    return hashlib.sha256(f"{l.source}|{basis}".encode()).hexdigest()


class Store:
    def __init__(self, db_path: str | Path):
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(db_path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        existing = {r[1] for r in self.db.execute("PRAGMA table_info(listings)")}
        for col, decl in MIGRATION_COLUMNS.items():
            if col not in existing:
                self.db.execute(f"ALTER TABLE listings ADD COLUMN {col} {decl}")
        # pre-v6 rows: treat first sighting as the last one until re-seen
        self.db.execute("UPDATE listings SET last_seen=first_seen WHERE last_seen IS NULL")
        self.db.commit()

    def has(self, l: Listing) -> bool:
        return self.db.execute("SELECT 1 FROM listings WHERE dedupe_key=?",
                               (content_key(l),)).fetchone() is not None

    def add(self, l: Listing, priority: str) -> bool:
        cur = self.db.execute(
            "INSERT OR IGNORE INTO listings (dedupe_key,url,source,search_type,price,address,"
            "neighborhood,beds,baths,no_fee,available_date,posted_date,priority,is_new,"
            "broker,image_url,open_house,update_label,last_seen) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,?,?,datetime('now'))",
            (content_key(l), l.url, l.source, l.search_type, l.price, l.address,
             l.neighborhood, l.beds, l.baths, int(l.no_fee), l.available_date, l.posted_date,
             priority, getattr(l, "broker", ""), getattr(l, "image_url", ""),
             int(getattr(l, "open_house", False)), getattr(l, "update_label", "")))
        if cur.rowcount != 1:
            key = content_key(l)
            # Duplicate = the listing was re-seen: bump last_seen and enrich any
            # fields the stored row is missing (older parser versions).
            self.db.execute(
                "UPDATE listings SET last_seen=datetime('now'), "
                "image_url = CASE WHEN image_url IS NULL OR image_url='' THEN ? ELSE image_url END, "
                "broker    = CASE WHEN broker    IS NULL OR broker=''    THEN ? ELSE broker    END, "
                "update_label = CASE WHEN update_label IS NULL OR update_label='' THEN ? ELSE update_label END, "
                "open_house = CASE WHEN open_house=0 THEN ? ELSE open_house END "
                "WHERE dedupe_key = ?",
                (getattr(l, "image_url", ""), getattr(l, "broker", ""),
                 getattr(l, "update_label", ""), int(getattr(l, "open_house", False)), key))
            # Price moved: remember where it was, take the new one, and adopt the
            # re-scored priority (a drop can flip MEDIUM -> HIGH). Status (saved/
            # dead) and the user's nickname/notes are never touched.
            row = self.db.execute("SELECT price FROM listings WHERE dedupe_key=?",
                                  (key,)).fetchone()
            if row and l.price and row["price"] != l.price:
                self.db.execute(
                    "UPDATE listings SET prev_price=?, price=?, "
                    "price_changed_at=datetime('now'), priority=? WHERE dedupe_key=?",
                    (row["price"], l.price, priority, key))
        self.db.commit()
        return cur.rowcount == 1

    def active(self) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM listings WHERE status != 'dead' ORDER BY first_seen DESC, id DESC")]

    def saved(self) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM listings WHERE status = 'saved' ORDER BY first_seen DESC, id DESC")]

    def set_status(self, listing_id: int, status: str) -> bool:
        """status in ('new','saved','dead'); the CHECK constraint rejects others."""
        cur = self.db.execute("UPDATE listings SET status = ? WHERE id = ?", (status, listing_id))
        self.db.commit()
        return cur.rowcount == 1

    def clear_new(self):
        """Reset the new flag so only the next pull's additions read as fresh."""
        self.db.execute("UPDATE listings SET is_new=0")
        self.db.commit()

    def deleted(self) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM listings WHERE status='dead' ORDER BY deleted_at DESC, id DESC")]

    def mark_deleted(self, listing_id: int):
        self.db.execute("UPDATE listings SET deleted_at=datetime('now') WHERE id=?", (listing_id,))
        self.db.commit()

    def restore(self, listing_id: int) -> bool:
        cur = self.db.execute("UPDATE listings SET status='new', deleted_at=NULL WHERE id=?",
                              (listing_id,))
        self.db.commit()
        return cur.rowcount == 1

    def set_note(self, listing_id: int, text: str) -> bool:
        cur = self.db.execute("UPDATE listings SET notes=? WHERE id=?", (text, listing_id))
        self.db.commit()
        return cur.rowcount == 1

    def set_nickname(self, listing_id: int, text: str) -> bool:
        cur = self.db.execute("UPDATE listings SET nickname=? WHERE id=?", (text, listing_id))
        self.db.commit()
        return cur.rowcount == 1

    def set_rating(self, listing_id: int, rating) -> bool:
        cur = self.db.execute("UPDATE listings SET rating=? WHERE id=?", (rating, listing_id))
        self.db.commit()
        return cur.rowcount == 1

    def set_coords(self, listing_id: int, lat: float, lng: float, bbl: str = ""):
        self.db.execute("UPDATE listings SET lat=?, lng=?, bbl=?, geocode_tried=1 WHERE id=?",
                        (lat, lng, bbl, listing_id))
        self.db.commit()

    def mark_geocode_failed(self, listing_id: int):
        self.db.execute("UPDATE listings SET geocode_tried=1 WHERE id=?", (listing_id,))
        self.db.commit()

    def needs_geocode(self) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM listings WHERE status!='dead' AND lat IS NULL AND geocode_tried=0")]

    def set_station(self, listing_id: int, name: str, lines: str, walk_min: float):
        self.db.execute(
            "UPDATE listings SET station_name=?, station_lines=?, station_walk_min=? WHERE id=?",
            (name, lines, walk_min, listing_id))
        self.db.commit()

    def set_building(self, listing_id: int, facts: dict | None):
        """Store PLUTO facts (or just mark tried when facts is None)."""
        if facts:
            self.db.execute(
                "UPDATE listings SET bldg_class=?, floors=?, units=?, year_built=?, "
                "building_tried=1 WHERE id=?",
                (facts.get("bldg_class", ""), facts.get("floors"), facts.get("units"),
                 facts.get("year_built"), listing_id))
        else:
            self.db.execute("UPDATE listings SET building_tried=1 WHERE id=?", (listing_id,))
        self.db.commit()

    def needs_building(self) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM listings WHERE status!='dead' AND building_tried=0 "
            "AND bbl IS NOT NULL AND bbl != ''")]

    def needs_detail(self) -> list[dict]:
        """Craigslist rows whose search cards lacked beds/baths/availability."""
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM listings WHERE status!='dead' AND source='craigslist' "
            "AND detail_tried=0 AND url IS NOT NULL AND url != ''")]

    def set_detail(self, listing_id: int, det: dict | None,
                   search_type: str | None = None, priority: str | None = None):
        """Store detail-page facts (never overwriting known values) and mark
        tried. Optionally re-file the listing now that its true beds are known."""
        if det:
            self.db.execute(
                "UPDATE listings SET detail_tried=1, "
                "beds  = COALESCE(beds, ?), baths = COALESCE(baths, ?), "
                "available_date = CASE WHEN available_date IS NULL OR available_date='' "
                "THEN ? ELSE available_date END WHERE id=?",
                (det.get("beds"), det.get("baths"), det.get("available_date") or "", listing_id))
        else:
            self.db.execute("UPDATE listings SET detail_tried=1 WHERE id=?", (listing_id,))
        if search_type is not None:
            self.db.execute("UPDATE listings SET search_type=? WHERE id=?",
                            (search_type, listing_id))
        if priority is not None:
            self.db.execute("UPDATE listings SET priority=? WHERE id=?",
                            (priority, listing_id))
        self.db.commit()

    def needs_station(self) -> list[dict]:
        """Rows with coords but no station yet (e.g. geocoded before v4)."""
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM listings WHERE status!='dead' AND lat IS NOT NULL "
            "AND station_name IS NULL")]

    def needs_bbl(self) -> list[dict]:
        """Rows geocoded before v4: coords exist but the tax-lot id was never
        captured, so building facts can't be looked up yet."""
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM listings WHERE status!='dead' AND lat IS NOT NULL "
            "AND (bbl IS NULL OR bbl='') AND building_tried=0")]

    def set_bbl(self, listing_id: int, bbl: str):
        self.db.execute("UPDATE listings SET bbl=? WHERE id=?", (bbl, listing_id))
        self.db.commit()

    def counts(self) -> dict:
        out = {"high": 0, "medium": 0, "low": 0, "total": 0}
        for r in self.db.execute("SELECT priority, COUNT(*) n FROM listings "
                                 "WHERE status != 'dead' GROUP BY priority"):
            out[r["priority"]] = r["n"]
        out["total"] = out["high"] + out["medium"] + out["low"]
        return out
