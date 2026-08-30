"""Craigslist NYC apartments — parses the static no-JS results Craigslist ships,
across whichever boroughs the caller asks for (see `fetch`'s `areas` param)."""
import html as html_mod
import re
from urllib.parse import urlencode

from . import http
from .config import Config, Search
from .models import Listing

# borough -> craigslist "area" code used in the search URL path. jsy is the
# NYC site's ALL-of-north-Jersey subarea — fetch() filters it to Jersey City.
AREA_CODE = {"manhattan": "mnh", "bronx": "brx", "brooklyn": "brk",
             "queens": "que", "staten_island": "stn", "jersey_city": "jsy"}
BASE = "https://newyork.craigslist.org/search"

JC_KEEP_RE = re.compile(r"jersey\s*city|journal square|paulus hook|exchange place"
                        r"|mcginley square|bergen[- ]lafayette", re.I)


def _base_for(area: str) -> str:
    return f"{BASE}/{area}/apa"


ITEM_RE = re.compile(
    r'<li class="cl-static-search-result"[^>]*title="(?P<title>[^"]*)".*?'
    r'href="(?P<url>[^"]+)".*?class="price">\s*\$(?P<price>[\d,]+).*?'
    r'class="location">\s*(?P<loc>[^<]*?)\s*<', re.S)


def search_url(s: Search, area: str = "mnh") -> str:
    q = {"max_price": s.max_price, "min_bedrooms": int(s.beds_min), "max_bedrooms": int(s.beds_max)}
    if s.baths_min:
        q["min_bathrooms"] = int(s.baths_min)
    return f"{_base_for(area)}?{urlencode(q)}"


def parse(html: str, search_type: str) -> list[Listing]:
    out = []
    for m in ITEM_RE.finditer(html):
        title = html_mod.unescape(m.group("title"))
        out.append(Listing(
            url=m.group("url").split("?")[0], source="craigslist", search_type=search_type,
            price=int(m.group("price").replace(",", "")), address=title,
            neighborhood=html_mod.unescape(m.group("loc")), no_fee="no fee" in title.lower()))
    return out


def fetch(cfg: Config, get=http.get, sleep=http.polite_sleep,
          areas: tuple = ("mnh",)) -> list[Listing]:
    """areas: craigslist area codes to search, e.g. ("mnh", "brk"). Defaults to
    Manhattan-only for backward compatibility with direct/legacy callers that
    don't pass boroughs explicitly -- ingest.run_sources derives the real set
    from the user's selected boroughs (see geogates) and passes it in. One
    request per (search, area), sequential, with the existing polite sleep
    after every request."""
    out = []
    for s in cfg.searches:
        for area in areas:
            rows = parse(get(search_url(s, area)), s.name)
            if area == "jsy":   # subarea spans north Jersey; keep JC only
                rows = [r for r in rows
                        if JC_KEEP_RE.search(f"{r.address} {r.neighborhood}")]
            out += rows
            sleep()
    return out
