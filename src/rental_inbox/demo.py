"""Seed data for `rental-inbox serve --demo` — a throwaway instance anyone can
open with zero Gmail/config to see the full dashboard (table + map + saved +
price-drop badges). Deterministic (index-based, no `random`/`datetime.now()`
variation) so `seed()` is idempotent: re-running it adds zero rows because
`Store.add` dedupes on (source, address)."""
from .models import Listing
from .store import Store

# 13 real Manhattan/Brooklyn/Jersey City neighborhood anchors: (name, lat,
# lng, street-fn). street-fn(i) builds a plausible-looking address for
# listing index i.
ANCHORS = [
    ("Hell's Kitchen",     40.763, -73.992, lambda i: f"{200 + i * 7} W {38 + i} St"),
    ("Chelsea",            40.746, -74.001, lambda i: f"{200 + i * 7} W {20 + i} St"),
    ("West Village",       40.734, -74.006, lambda i: f"{100 + i * 3} Bank St"),
    ("East Village",       40.727, -73.987, lambda i: f"{200 + i * 7} E {7 + i} St"),
    ("Lower East Side",    40.717, -73.985, lambda i: f"{100 + i * 5} Orchard St"),
    ("Upper West Side",    40.787, -73.976, lambda i: f"{200 + i * 7} W {85 + i} St"),
    ("Upper East Side",    40.773, -73.955, lambda i: f"{200 + i * 7} E {75 + i} St"),
    ("Murray Hill",        40.748, -73.978, lambda i: f"{200 + i * 7} E {35 + i} St"),
    ("Greenpoint",         40.730, -73.954, lambda i: f"{100 + i * 4} Franklin St"),
    ("Williamsburg",       40.714, -73.961, lambda i: f"{100 + i * 4} Bedford Ave"),
    ("Park Slope",         40.672, -73.977, lambda i: f"{100 + i * 4} 7th Ave"),
    ("Brooklyn Heights",   40.696, -73.993, lambda i: f"{100 + i * 4} Montague St"),
    ("Jersey City",        40.721, -74.043, lambda i: f"{100 + i * 4} Grove St"),
]

SOURCES = ["streeteasy", "zillow", "craigslist"]
PRIORITIES = ["high", "medium", "low"]
NUM_LISTINGS = 40
# Indices (mod NUM_LISTINGS) that ship with a price already dropped from a
# higher starting point, so the table shows some "price drop" badges.
PRICE_DROP_STEP = 7
# Fixed indices pre-marked as "saved" so the Saved filter/email button have
# something to show out of the box.
SAVED_INDICES = (2, 9, 21)


def _build(i: int) -> dict:
    name, lat, lng, street = ANCHORS[i % len(ANCHORS)]
    price = 2400 + (i % 26) * 100          # cycles 2400..4900
    orig_price = price + 400 if i % PRICE_DROP_STEP == 0 else None
    return {
        "address": street(i),
        "neighborhood": name,
        "lat": lat + ((i % 5) - 2) * 0.0025,
        "lng": lng + ((i % 7) - 3) * 0.0025,
        "price": price,
        "orig_price": orig_price,
        "beds": float(i % 3),
        "no_fee": i % 2 == 0,
        "source": SOURCES[i % len(SOURCES)],
        "priority": PRIORITIES[i % len(PRIORITIES)],
        "saved": i in SAVED_INDICES,
    }


LISTINGS = [_build(i) for i in range(NUM_LISTINGS)]


def _listing(item: dict, price: int) -> Listing:
    return Listing(url="", source=item["source"], search_type="demo", price=price,
                   address=item["address"], neighborhood=item["neighborhood"],
                   beds=item["beds"], baths=1.0, no_fee=item["no_fee"])


def seed(store: Store) -> int:
    """Insert the demo listing set. Idempotent: dedupe is by (source, address),
    so a second call (e.g. the demo home persists across `serve --demo`
    restarts) adds zero rows and leaves prices/status alone.

    Drop-badge rows need special care: Store.add's dup path treats ANY price
    change on an already-known address as a real price move (updating
    prev_price/price). So the two-step "insert at orig_price, then drop to
    price" choreography that manufactures prev_price must run ONLY the very
    first time a row is created — never again. `store.has()` (keyed on the
    same source+address dedupe key as `add()`, independent of price) is
    checked *before* touching the row, so every later call for that address
    goes straight through the single-price branch below, which is a true
    no-op once the stored price already matches."""
    added = 0
    for item in LISTINGS:
        final = _listing(item, item["price"])
        if item["orig_price"] and not store.has(final):
            # Brand-new drop row: insert at the original (higher) price,
            # then immediately "drop" it — this rides Store.add's own
            # price-moved bookkeeping to set prev_price/price_changed_at.
            store.add(_listing(item, item["orig_price"]), item["priority"])
            store.add(final, item["priority"])
            added += 1
        else:
            # Every other case (no drop, or a drop row on a reseed): a
            # single add() at the FINAL price. On reseed this matches the
            # stored price exactly, so Store.add's dup path sees no price
            # change and touches nothing.
            if store.add(final, item["priority"]):
                added += 1

    by_address = {r["address"]: r for r in store.active()}
    for item in LISTINGS:
        row = by_address.get(item["address"])
        if not row:
            continue
        store.set_coords(row["id"], item["lat"], item["lng"])
        if item["saved"]:
            store.set_status(row["id"], "saved")
    return added
