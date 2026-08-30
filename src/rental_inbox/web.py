"""Local dashboard: listings view, pull button, and first-run setup.
Binds to 127.0.0.1 only; no listing data or credentials leave the machine
(the Gmail app password is written to the local .env, never anywhere else)."""
import asyncio
import imaplib
import os
import re
import threading
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import building as building_mod
from . import config as config_mod
from . import configwrite
from . import email_out
from . import geogates
from . import ingest as ingest_mod
from . import metro
from .geocode import geocode, geocode_full, census_geocode
from .mail import PASS_ENV, MailError
from .sources import rentcast
from .store import Store

# dashboard action -> stored status
ACTIONS = {"save": "saved", "unsave": "new", "dismiss": "dead"}
PLACEHOLDER_USER = "you@gmail.com"
MAP_BATCH = 40   # geocode at most this many un-located listings per /api/map call

# One inbox check at a time (manual button + background loop share this).
CHECK_LOCK = threading.Lock()
LAST_CHECK = {"at": None, "new": 0, "error": None}


def _record_check(stats=None, error=None):
    LAST_CHECK.update(at=datetime.now().isoformat(timespec="seconds"),
                      new=(stats or {}).get("new", 0),
                      error=error)


def full_check(cfg, imap, store):
    """One complete check across every connector: email (when configured),
    Craigslist, RentCast (daily budget). A failed connector never blocks the
    others. Returns (stats, mail_error)."""
    gates = _gates()
    stats, mail_error = ingest_mod.empty_stats(), None
    if os.environ.get(PASS_ENV):
        try:
            stats = ingest_mod.pull(cfg, imap, store, gates=gates)
        except MailError as e:
            mail_error = str(e)
    else:
        mail_error = (f"{PASS_ENV} is not set — connect your Gmail in Settings "
                      "to read alert emails. (Other sources still run.)")
    enabled = config_mod.load_sources(_cfg_path())
    sources_dir = _cfg_path().parent / "sources"
    src_stats, _failed = ingest_mod.run_sources(cfg, store, enabled, gates=gates,
                                                sources_dir=sources_dir)
    stats = ingest_mod.merge_stats(stats, src_stats)
    if enabled.get("rentcast") and os.environ.get(rentcast.KEY_ENV) and _rentcast_due():
        try:
            stats = ingest_mod.merge_stats(
                stats, ingest_mod.ingest_listings(
                    cfg, store, rentcast.fetch(cfg, os.environ[rentcast.KEY_ENV]), gates=gates))
            _rentcast_stamp()
        except Exception as e:  # noqa: BLE001 — budgeted extra, never fatal
            print(f"rentcast failed: {e}", file=__import__("sys").stderr)
    enrich_details(cfg, store)
    enrich(store, gates=gates)
    enforce_geo(store, gates)
    return stats, mail_error


def _rentcast_stamp_path() -> Path:
    return _cfg_path().parent / "data" / "rentcast_last_pull"


def _rentcast_due() -> bool:
    p = _rentcast_stamp_path()
    today = datetime.now().strftime("%Y-%m-%d")
    return not (p.exists() and p.read_text(encoding="utf-8").strip() == today)


def _rentcast_stamp():
    p = _rentcast_stamp_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(datetime.now().strftime("%Y-%m-%d"), encoding="utf-8")


def _background_check():
    """One auto-check pass. Skips (rather than queues) if a check is running."""
    if not CHECK_LOCK.acquire(blocking=False):
        return
    try:
        cfg, imap, store = _ctx()
        stats, mail_error = full_check(cfg, imap, store)
        _record_check(stats=stats,
                      error=mail_error if stats["found"] == 0 else None)
    finally:
        CHECK_LOCK.release()


async def _check_loop():
    if os.environ.get("RENTAL_INBOX_DEMO"):
        return   # demo mode: seeded once at startup, never re-checks the (fake) inbox
    while True:
        try:
            _, imap, _ = _ctx()
            minutes = imap.check_every_minutes
        except Exception:
            minutes = 30
        # sleep first so server startup / tests never wait on IMAP
        await asyncio.sleep(max(minutes, 1) * 60)
        if minutes > 0:
            await asyncio.to_thread(_background_check)


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(_check_loop())
    yield
    task.cancel()


app = FastAPI(title="rental-inbox", lifespan=lifespan)
STATIC = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def _cfg_path() -> Path:
    from .cli import default_config, ensure_config
    return ensure_config(os.environ.get("RENTAL_INBOX_CONFIG") or default_config())


def _ctx():
    cfg_path = _cfg_path()
    config_mod.load_env(cfg_path.parent)
    cfg, imap = config_mod.load(cfg_path)
    store = Store(cfg_path.parent / "data" / "listings.db")
    return cfg, imap, store


def _configured(imap) -> bool:
    return bool(imap.user and imap.user != PLACEHOLDER_USER
                and os.environ.get(PASS_ENV))


@app.get("/", response_class=HTMLResponse)
def index():
    return (STATIC / "index.html").read_text(encoding="utf-8")


# Anchor geocoded once per address per process (one network call, then cached).
ANCHOR_CACHE: dict = {}


def _anchor():
    addr = config_mod.load_anchor(_cfg_path())
    if not addr:
        return "", None
    if addr not in ANCHOR_CACHE:
        full = geocode_full(addr)
        # keep the geocoder's resolved label: if it matched the wrong place
        # (building names are unreliable; street addresses work best), the UI
        # shows exactly what it matched instead of hiding the mistake.
        ANCHOR_CACHE[addr] = ({"label": full.get("label") or addr,
                               "lat": full["lat"], "lng": full["lng"]}
                              if full else None)
    return addr, ANCHOR_CACHE[addr]


@app.get("/api/listings")
def listings():
    cfg, imap, store = _ctx()
    anchor_text, anchor = _anchor()
    return {
        "listings": store.active(),
        "archived": store.deleted(),
        "counts": store.counts(),
        "saved": len(store.saved()),
        "searches": [{"name": s.name, "max_price": s.max_price} for s in cfg.searches],
        "user": imap.user if imap.user != PLACEHOLDER_USER else "",
        "email_to": cfg.email.to,
        "configured": _configured(imap),
        "last_check": dict(LAST_CHECK),
        "check_every_minutes": imap.check_every_minutes,
        "anchor_text": anchor_text,
        "anchor": anchor,
        "demo": bool(os.environ.get("RENTAL_INBOX_DEMO")),
    }


GMAIL_RE = re.compile(r".+@gmail\.com")


def imap_login_ok(user: str, password: str) -> bool:
    """One throwaway IMAP login/logout — module-level indirection so tests can
    monkeypatch it (same pattern as `detail_fetch`)."""
    try:
        M = imaplib.IMAP4_SSL("imap.gmail.com")
        try:
            M.login(user, password)
        finally:
            try:
                M.logout()
            except Exception:
                pass
        return True
    except Exception:
        return False


class SearchRow(BaseModel):
    name: str
    max_price: int
    beds_min: int = 0
    beds_max: int = 99
    baths_min: int = 0


class Settings(BaseModel):
    gmail: str = ""
    app_password: str = ""
    email_to: str = ""
    boroughs: list[str] | None = None
    bounds: list[float] | None = None
    anchor: str = ""
    no_fee_preferred: bool = True
    move_in: str = ""
    searches: list[SearchRow] = []
    new_per_check: int = 10
    check_every_minutes: int = 30


class _SettingsError(Exception):
    pass


def _settings_configured(settings: dict) -> bool:
    gmail = settings.get("gmail", "")
    return bool(gmail and gmail != PLACEHOLDER_USER and os.environ.get(PASS_ENV))


def _settings_write(body: Settings) -> dict:
    """Validate + persist a wizard settings POST. Starts from the settings
    already on disk and overlays only the fields the caller actually set
    (so wizard-invisible passthroughs — areas/sources/legacy max_lat — survive
    a partial save). Raises `_SettingsError` on validation failure; on success
    writes config.toml + (when a password was supplied) .env, clears the
    anchor cache, and returns the fresh settings dict with `configured`."""
    gmail = body.gmail.strip()
    password = body.app_password.replace(" ", "").strip()

    cfg_path = _cfg_path()
    base = configwrite.read_settings(cfg_path)
    posted = body.model_dump(exclude_unset=True, exclude={"app_password"})
    if "gmail" in posted:
        posted["gmail"] = gmail
    merged = {**base, **posted}
    if "boroughs" in posted or "bounds" in posted:
        # the user expressed a new-style area choice — the legacy max_lat
        # knob no longer applies (see configwrite module docstring).
        merged.pop("max_lat", None)
    if "boroughs" in posted and not posted["boroughs"]:
        raise _SettingsError("pick at least one area")

    if gmail and not GMAIL_RE.fullmatch(gmail):
        raise _SettingsError("that doesn't look like a Gmail address")
    if password and len(password) < 16:
        raise _SettingsError("that doesn't look like a Gmail app password "
                              "(16 characters, from myaccount.google.com/apppasswords)")
    searches = merged.get("searches") or []
    if not searches:
        raise _SettingsError("add at least one search")
    for s in searches:
        if s["max_price"] <= 0 or not (0 <= s["beds_min"] <= s["beds_max"]):
            raise _SettingsError(f"bad search row: {s.get('name', '')}")
    if gmail and password and not imap_login_ok(gmail, password):
        raise _SettingsError(
            "Gmail app password didn't work — check the address, that IMAP is "
            "enabled in Gmail settings, and that you used an app password "
            "(not your normal one). App passwords need 2-Step Verification, "
            "and some work/school accounts don't offer them — you can also "
            "Skip and run on scrapers only.")

    configwrite.write_config(cfg_path, merged)
    ANCHOR_CACHE.clear()   # re-geocode on next listings load
    if password:
        envp = cfg_path.parent / ".env"
        lines = [l for l in (envp.read_text(encoding="utf-8").splitlines() if envp.exists() else [])
                 if not l.startswith(f"{PASS_ENV}=")]
        lines.append(f"{PASS_ENV}={password}")
        envp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        envp.chmod(0o600)
        os.environ[PASS_ENV] = password

    settings = configwrite.read_settings(cfg_path)
    settings["configured"] = _settings_configured(settings)
    return settings


@app.get("/api/settings")
def get_settings():
    settings = configwrite.read_settings(_cfg_path())
    settings["configured"] = _settings_configured(settings)
    return settings


@app.post("/api/settings")
def post_settings(body: Settings):
    """Wizard/Settings-page save: full settings dict + optional app_password.
    Localhost-only app; the password value is never logged or echoed back."""
    try:
        return _settings_write(body)
    except _SettingsError as e:
        return JSONResponse({"error": str(e)}, status_code=400)


class Setup(BaseModel):
    gmail: str
    app_password: str
    email_to: str = ""
    anchor: str = ""


@app.post("/api/setup")  # legacy shim
def setup(body: Setup):
    """First-run setup from the OLD dashboard card. The Mac .app's cached
    frontend may still call this shape; map it onto /api/settings — every
    other field (searches, boroughs, etc.) is inherited from the config
    already on disk."""
    try:
        settings = _settings_write(Settings(
            gmail=body.gmail, app_password=body.app_password,
            email_to=body.email_to, anchor=body.anchor))
    except _SettingsError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return {"ok": True, "user": settings["gmail"], "email_to": settings["email_to"]}


@app.post("/api/pull")
def pull():
    if os.environ.get("RENTAL_INBOX_DEMO"):
        return JSONResponse({"error": "demo mode — checks disabled"}, status_code=400)
    cfg, imap, store = _ctx()
    with CHECK_LOCK:   # wait for any background check, never run two at once
        stats, mail_error = full_check(cfg, imap, store)
    if mail_error and stats["found"] == 0:
        _record_check(error=mail_error)
        return JSONResponse({"error": mail_error}, status_code=400)
    _record_check(stats=stats, error=None)
    return {"stats": stats, "summary": ingest_mod.summary_line(stats),
            "mail_error": mail_error, "user": imap.user}


class Rate(BaseModel):
    rating: str | None = None


class Note(BaseModel):
    text: str = ""


@app.post("/api/listings/{listing_id}/rate")
def rate(listing_id: int, body: Rate):
    if body.rating not in (None, "like", "dislike"):
        return JSONResponse({"error": "bad rating"}, status_code=400)
    _, _, store = _ctx()
    if not store.set_rating(listing_id, body.rating):
        return JSONResponse({"error": "not found"}, status_code=404)
    return {"ok": True}


@app.post("/api/listings/{listing_id}/note")
def note(listing_id: int, body: Note):
    _, _, store = _ctx()
    if not store.set_note(listing_id, body.text):
        return JSONResponse({"error": "not found"}, status_code=404)
    return {"ok": True}


@app.post("/api/listings/{listing_id}/name")
def name(listing_id: int, body: Note):
    _, _, store = _ctx()
    if not store.set_nickname(listing_id, body.text):
        return JSONResponse({"error": "not found"}, status_code=404)
    return {"ok": True}


@app.post("/api/listings/{listing_id}/restore")
def restore(listing_id: int):
    _, _, store = _ctx()
    if not store.restore(listing_id):
        return JSONResponse({"error": "not found"}, status_code=404)
    return {"ok": True}


@app.get("/api/deleted")
def deleted():
    _, _, store = _ctx()
    return {"listings": store.deleted()}


@app.post("/api/add")
def add_listings(body: list[dict]):
    """Browser-pass ingest: accepts a JSON array of listings (the same shape the
    nyc-apartment-hunt Claude skill emits) and runs them through the normal
    classify -> score -> dedupe -> enrich pipeline. Localhost-only like all else."""
    from .models import Listing
    cfg, _, store = _ctx()
    listings, invalid = [], 0
    for d in body if isinstance(body, list) else []:
        try:
            if not d.get("price") or not (d.get("address") or d.get("url")):
                raise ValueError("missing price/address")
            listings.append(Listing(
                url=str(d.get("url") or ""), source=str(d.get("source") or "manual"),
                search_type="", price=int(d["price"]),
                address=str(d.get("address") or ""),
                neighborhood=str(d.get("neighborhood") or ""),
                beds=None if d.get("beds") is None else float(d["beds"]),
                baths=None if d.get("baths") is None else float(d["baths"]),
                no_fee=bool(d.get("no_fee", False)),
                available_date=str(d.get("available_date") or ""),
                broker=str(d.get("broker") or ""),
                image_url=str(d.get("image_url") or "")))
        except (ValueError, TypeError):
            invalid += 1
    stats = ingest_mod.ingest_listings(cfg, store, listings)
    enrich(store, gates=_gates())
    return {"stats": stats, "invalid": invalid,
            "summary": ingest_mod.summary_line(stats)}


DETAIL_BATCH = 12


def enrich_details(cfg, store: Store, limit: int = DETAIL_BATCH) -> None:
    """Craigslist search cards omit beds/baths/availability — the listing PAGE
    has them (and craigslist doesn't block us). Fetch once per kept listing.
    With the true beds known, re-file the listing; if it no longer matches any
    [[search]] (e.g. a 3BR that slipped into studio_1br), archive it."""
    import time

    from .hunt.score import matches, priority as score_priority

    from .models import Listing

    for row in store.needs_detail()[:limit]:
        det = detail_fetch(row["url"])
        if not det:
            store.set_detail(row["id"], None)
            continue
        merged = Listing(
            url=row["url"], source=row["source"], search_type="",
            price=row["price"], address=row["address"] or "",
            neighborhood=row["neighborhood"] or "",
            beds=row["beds"] if row["beds"] is not None else det.get("beds"),
            baths=row["baths"] if row["baths"] is not None else det.get("baths"),
            no_fee=bool(row["no_fee"]),
            available_date=row["available_date"] or det.get("available_date") or "")
        s = next((x for x in cfg.searches if matches(merged, x)), None)
        if s:
            store.set_detail(row["id"], det, search_type=s.name,
                             priority=score_priority(merged, s, cfg))
        else:   # the real layout disqualifies it — archive, restorable
            store.set_detail(row["id"], det)
            store.set_status(row["id"], "dead")
            store.mark_deleted(row["id"])
        time.sleep(0.8)   # polite: sequential, sub-QPS


def detail_fetch(url):
    """Module-level indirection so tests can monkeypatch it."""
    from .sources import craigslist_detail
    return craigslist_detail.fetch_detail(url)


def enforce_geo(store: Store, gates: geogates.GeoGates) -> int:
    """Permanent geography gate over rows whose coords/BBL are now known:
    outside the selected boroughs (BBL borough digit) or outside the drawn
    bounds → auto-archived (restorable from 'All incl. archived'). Idempotent."""
    n = 0
    for row in store.active():
        reason = geogates.outside_geo(row["bbl"], row["lat"], row["lng"], gates)
        if reason:
            store.set_status(row["id"], "dead")
            store.mark_deleted(row["id"])
            n += 1
    return n


def _gates() -> geogates.GeoGates:
    return geogates.load_gates(_cfg_path())


# Jersey City sanity box (south, west, north, east): a census fallback hit
# outside it means the geocoder matched some other Newark Ave in America.
JC_BOX = (40.661, -74.117, 40.772, -74.020)
JC_TEXT_RE = re.compile(geogates.BOROUGH_WORDS["J"], re.I)


def _jc_fallback(row) -> dict | None:
    hay = f"{row['address']} {row.get('neighborhood') or ''}"
    if not JC_TEXT_RE.search(hay):
        return None
    addr = row["address"]
    if "jersey city" not in addr.lower():
        addr = f"{addr}, Jersey City, NJ"
    full = census_geocode(addr)
    if not full:
        return None
    s, w, n, e = JC_BOX
    if not (s <= full["lat"] <= n and w <= full["lng"] <= e):
        return None
    return full


def enrich(store: Store, limit: int = MAP_BATCH, gates=None) -> int:
    """Fill in coords+BBL (GeoSearch), nearest station (local math) and building
    facts (PLUTO) for rows that lack them. Cached in the DB — each listing costs
    at most two external calls, once, ever. Returns rows still awaiting geocode."""
    for row in store.needs_geocode()[:limit]:
        jc_ish = (gates is not None and "J" in gates.borough_digits
                  and JC_TEXT_RE.search(f"{row['address']} {row.get('neighborhood') or ''}"))
        full = _jc_fallback(row) if jc_ish else geocode_full(row["address"])
        if full:
            store.set_coords(row["id"], full["lat"], full["lng"], full["bbl"])
            if not full["bbl"]:
                store.set_building(row["id"], None)   # no tax lot → nothing to look up
        else:
            store.mark_geocode_failed(row["id"])
    # rows geocoded before v4 have coords but no tax-lot id — fetch it once
    for row in store.needs_bbl()[:limit]:
        full = geocode_full(row["address"])
        if full and full["bbl"]:
            store.set_bbl(row["id"], full["bbl"])
        else:
            store.set_building(row["id"], None)   # stop retrying
    # nearest station is pure local math over cached coords
    for row in store.needs_station():
        st = metro.nearest(row["lat"], row["lng"])
        if st:
            store.set_station(row["id"], st[0], st[1], st[2])
    for row in store.needs_building()[:limit]:
        store.set_building(row["id"], building_mod.lookup(row["bbl"]))
    return len(store.needs_geocode())


@app.get("/api/map")
def map_data():
    """Active listings with coordinates. Enriches up to MAP_BATCH un-located ones
    per call (cached in the DB), returning `pending` so the client can poll."""
    _, _, store = _ctx()
    pending = enrich(store, gates=_gates())
    enforce_geo(store, _gates())
    listings = store.active()
    unmapped = sum(1 for l in listings if l["lat"] is None and l["geocode_tried"])
    return {"listings": listings, "pending": pending, "unmapped": unmapped}


# Generic status action (save/unsave/dismiss). Registered AFTER the specific
# routes above so /rate, /note, /restore don't fall into this catch-all.
@app.post("/api/listings/{listing_id}/{action}")
def listing_action(listing_id: int, action: str):
    if action not in ACTIONS:
        return JSONResponse({"error": f"unknown action: {action}"}, status_code=404)
    _, _, store = _ctx()
    if not store.set_status(listing_id, ACTIONS[action]):
        return JSONResponse({"error": "listing not found"}, status_code=404)
    if action == "dismiss":
        store.mark_deleted(listing_id)
    return {"ok": True, "id": listing_id, "status": ACTIONS[action]}


@app.post("/api/email-saved")
def email_saved():
    cfg, imap, store = _ctx()
    try:
        n = email_out.send_saved(imap, cfg.email.to, store.saved())
    except email_out.EmailError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return {"ok": True, "sent": n, "to": cfg.email.to}
