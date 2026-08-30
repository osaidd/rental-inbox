"""Turn listings from ANY connector (alert emails, Craigslist, RentCast, the
browser-pass /api/add) into scored rows.

Filtering IS the value: each listing is filed under the first [[search]] whose
caps it satisfies (narrowing the platform's own results further); a listing
matching no search is dropped. Dedupe by address merges the same apartment
arriving via different connectors."""
import re

from .hunt.config import Config, Search
from .hunt.score import matches, priority

from . import geogates
from . import mail as mail_mod
from . import plugins
from .config import Imap
from .sources import PARSERS
from .store import Store


def empty_stats() -> dict:
    return {"found": 0, "new": 0, "dup": 0, "skipped": 0, "high": 0, "medium": 0,
            "low": 0, "emails": 0}


def merge_stats(a: dict, b: dict) -> dict:
    return {k: a.get(k, 0) + b.get(k, 0) for k in empty_stats()}


def classify(listing, cfg: Config) -> Search | None:
    for s in cfg.searches:
        if matches(listing, s):
            return s
    return None


PRI_ORD = {"high": 0, "medium": 1, "low": 2}

# Permissive fallback when no gates are supplied (e.g. direct/legacy callers) —
# no borough restriction, no bounds. Real filtering comes from config via
# geogates.load_gates(), threaded down from web.py/cli.py.
DEFAULT_GATES = geogates.GeoGates(frozenset("12345"), None)

_JC_SIDE_RE = re.compile(geogates.BOROUGH_WORDS["J"], re.I)


def _cap_bucket(listing) -> tuple:
    """new_per_check is per [[search]] per Hudson side, so a flood of Manhattan
    HIGHs can't starve Jersey City rows out of a mixed config (and vice versa)."""
    hay = f"{listing.address} {listing.neighborhood or ''}"
    return (listing.search_type, bool(_JC_SIDE_RE.search(hay)))


def _craigslist_areas(gates: geogates.GeoGates | None) -> tuple:
    """Which craigslist area codes to fetch, derived from the SAME gates
    ingest_listings uses for its own geo pre-screen -- a user who picked
    Brooklyn should get Brooklyn craigslist rows too (was hardcoded to
    Manhattan). gates=None means a caller that never wired geo config through
    at all (direct/legacy callers, tests) -- keep the historical Manhattan-only
    fetch rather than silently fetching all 5 boroughs, which would 5x the
    polite-sleep wait for every such caller. Real callers (cli.py/web.py)
    always pass gates loaded from config, so this only matters for callers
    that explicitly didn't opt into geo config."""
    if gates is None:
        return ("mnh",)
    from .hunt import craigslist
    digit_to_area = {geogates.BOROUGH_DIGIT[name]: code
                     for name, code in craigslist.AREA_CODE.items()}
    return tuple(digit_to_area[d] for d in sorted(gates.borough_digits) if d in digit_to_area)


def _resolve_search(listing, cfg: Config) -> Search | None:
    """Scraped sources tag each listing with the [[search]] whose parameters
    fetched it. When beds are unknown, that tag is MORE reliable than blind
    classification — trust it (after a price check), and when the search's
    bedroom bracket is exact (e.g. 2–2), seed beds from it."""
    if listing.beds is None and listing.search_type:
        s = cfg.search_by_name(listing.search_type)
        if s and (listing.price or 0) <= s.max_price:
            if s.beds_min == s.beds_max:
                listing.beds = float(s.beds_min)
            return s
    return classify(listing, cfg)


def ingest_listings(cfg: Config, store: Store, listings, new_limit: int = 0,
                    gates: geogates.GeoGates | None = None) -> dict:
    """The shared pipeline: classify -> score -> store (dedupe/price-track).

    new_limit > 0 caps how many BRAND-NEW listings get stored PER [[search]]
    (best-scored first, so a flood becomes a digestible top-N per bucket).
    Already-known listings are never capped — their re-sighting still updates
    price/last_seen."""
    if gates is None:
        gates = DEFAULT_GATES
    stats = empty_stats()
    scored = []
    for listing in listings:
        stats["found"] += 1
        if geogates.outside_text(listing, gates):   # cheap ingest-time geo pre-screen
            stats["skipped"] += 1
            continue
        s = _resolve_search(listing, cfg)
        if not s:
            stats["skipped"] += 1
            continue
        listing.search_type = s.name
        scored.append((listing, priority(listing, s, cfg)))
    if new_limit > 0:   # best first, so the cap keeps the right ones
        scored.sort(key=lambda t: (PRI_ORD[t[1]], t[0].price or 0))
    new_counts: dict = {}
    for listing, pri in scored:
        bucket = _cap_bucket(listing)
        if (new_limit > 0 and new_counts.get(bucket, 0) >= new_limit
                and not store.has(listing)):
            stats["skipped"] += 1          # capped for this check; next check may take it
            continue
        if store.add(listing, pri):
            stats["new"] += 1
            stats[pri] += 1
            new_counts[bucket] = new_counts.get(bucket, 0) + 1
        else:
            stats["dup"] += 1
    return stats


def ingest(cfg: Config, store: Store, emails: list[tuple[str, str]],
          gates: geogates.GeoGates | None = None) -> dict:
    stats = empty_stats()
    for source, html in emails:
        parse = PARSERS.get(source)
        if not parse:
            continue
        stats = merge_stats(stats, ingest_listings(cfg, store, parse(html), gates=gates))
    return stats


def pull(cfg: Config, imap: Imap, store: Store, password=None, fetch=mail_mod.fetch,
        gates: geogates.GeoGates | None = None) -> dict:
    """Email pull: IMAP fetch -> ingest. `fetch` is injectable for tests.
    The new flag is cleared only after a SUCCESSFUL fetch — a failed check
    must not wipe which listings are fresh."""
    emails = fetch(imap, password=password)
    store.clear_new()
    stats = ingest(cfg, store, emails, gates=gates)
    stats["emails"] = len(emails)
    return stats


def run_sources(cfg: Config, store: Store, enabled: dict, fetchers=None,
                gates: geogates.GeoGates | None = None,
                sources_dir=None) -> tuple[dict, list]:
    """Run non-email connectors: built-ins (today: craigslist via the vendored
    hunt package) plus, when sources_dir is given, any drop-in plugin found
    there (see plugins.discover — presence in the folder is the toggle, no
    config entry needed). Returns (stats, failed_source_names). A blocked
    source never kills a check."""
    if fetchers is None:
        from .hunt import craigslist
        areas = _craigslist_areas(gates)
        fetchers = {"craigslist": lambda c, _fetch=craigslist.fetch, _areas=areas:
                    _fetch(c, areas=_areas)}
    stats, failed = empty_stats(), []
    limit = int(enabled.get("new_per_check", 0) or 0)
    for name, fetch in fetchers.items():
        if not enabled.get(name):
            continue
        try:
            stats = merge_stats(stats, ingest_listings(cfg, store, fetch(cfg),
                                                       new_limit=limit, gates=gates))
        except Exception as e:  # noqa: BLE001 — a blocked source must not kill the check
            failed.append(name)
            import sys
            print(f"source {name} failed: {e}", file=sys.stderr)
    if sources_dir is not None:
        for name, plugin_fetch in plugins.discover(sources_dir):
            try:
                listings = []
                for s in cfg.searches:
                    for row in (plugin_fetch(s) or []):
                        row.source = name
                        row.search_type = s.name
                        listings.append(row)
                stats = merge_stats(stats, ingest_listings(cfg, store, listings,
                                                           new_limit=limit, gates=gates))
            except Exception as e:  # noqa: BLE001 — a broken plugin must not kill the check
                failed.append(name)
                import sys
                print(f"source {name} failed: {e}", file=sys.stderr)
    return stats, failed


def summary_line(stats: dict) -> str:
    line = (f"found={stats['found']} new={stats['new']} dup={stats['dup']} "
            f"high={stats['high']} med={stats['medium']} low={stats['low']}")
    if stats.get("skipped"):
        line += f" skipped={stats['skipped']}"
    return line
