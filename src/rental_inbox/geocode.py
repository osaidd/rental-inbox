"""Geocode NYC addresses via the free, keyless NYC GeoSearch service.
Server-side only; results are cached in the DB so each address is looked up once."""
import json
import re
import urllib.parse
import urllib.request

BASE = "https://geosearch.planninglabs.nyc/v2/search"
UA = "rental-inbox/1.0 (personal apartment search)"


def _clean(address: str) -> str:
    return re.sub(r'\s*#\S+', '', address).strip()   # drop the unit (e.g. "#2A")


def search_url(address: str) -> str:
    return f"{BASE}?{urllib.parse.urlencode({'text': _clean(address), 'size': 1})}"


def _http_get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read().decode("utf-8", "replace")


def geocode_full(address: str, get=_http_get):
    """Return {"lat","lng","bbl"} for an address, or None. bbl (the NYC tax-lot
    id, from GeoSearch's addendum) may be "" when the service omits it."""
    if not address:
        return None
    try:
        data = json.loads(get(search_url(address)))
    except (OSError, ValueError):
        return None
    feats = data.get("features") or []
    if not feats:
        return None
    try:
        lng, lat = feats[0]["geometry"]["coordinates"]
        props = feats[0].get("properties") or {}
        bbl = str(((props.get("addendum") or {}).get("pad") or {}).get("bbl") or "")
        return {"lat": float(lat), "lng": float(lng), "bbl": bbl,
                "label": str(props.get("label") or "")}
    except (KeyError, ValueError, TypeError):
        return None


def geocode(address: str, get=_http_get):
    """Return (lat, lng) for an address, or None if it can't be located."""
    full = geocode_full(address, get=get)
    return (full["lat"], full["lng"]) if full else None


CENSUS = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"


def census_geocode(address: str, get=_http_get):
    """Keyless US Census geocoder — the non-NYC fallback (GeoSearch only knows
    the five boroughs). Returns {"lat","lng","bbl":"","label"} or None. bbl is
    always "" — there is no NYC tax lot outside NYC, so PLUTO is skipped."""
    if not address:
        return None
    q = urllib.parse.urlencode({"address": _clean(address),
                                "benchmark": "Public_AR_Current", "format": "json"})
    try:
        data = json.loads(get(f"{CENSUS}?{q}"))
        matches = (data.get("result") or {}).get("addressMatches") or []
        if not matches:
            return None
        c = matches[0]["coordinates"]
        return {"lat": float(c["y"]), "lng": float(c["x"]), "bbl": "",
                "label": str(matches[0].get("matchedAddress") or "")}
    except (OSError, ValueError, KeyError, TypeError):
        return None
