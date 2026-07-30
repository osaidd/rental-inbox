"""RentCast rental-listings connector (api.rentcast.io — keyed, free tier
50 calls/month). Off unless RENTAL_INBOX_RENTCAST_KEY is set; the caller
budgets pulls to once per day. Docs: developers.rentcast.io."""
import json
import urllib.parse
import urllib.request

from ..models import Listing

BASE = "https://api.rentcast.io/v1/listings/rental/long-term"
KEY_ENV = "RENTAL_INBOX_RENTCAST_KEY"


def _http_get(url: str, api_key: str) -> str:
    req = urllib.request.Request(url, headers={"X-Api-Key": api_key,
                                               "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def search_url(city: str = "New York", state: str = "NY", limit: int = 500) -> str:
    q = urllib.parse.urlencode({"city": city, "state": state,
                                "status": "Active", "limit": limit})
    return f"{BASE}?{q}"


def parse(payload: str) -> list[Listing]:
    """Map RentCast rows to Listings. Tolerant: rows missing price/address are
    skipped, unknown fields ignored."""
    try:
        rows = json.loads(payload)
    except ValueError:
        return []
    if isinstance(rows, dict):          # error envelope or {"listings": [...]}
        rows = rows.get("listings") or []
    out = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        price = r.get("price")
        address = r.get("formattedAddress") or r.get("addressLine1") or ""
        if not price or not address:
            continue
        out.append(Listing(
            url=f"https://app.rentcast.io/app?address={urllib.parse.quote(address)}",
            source="rentcast", search_type="", price=int(price),
            address=address.split(",")[0],
            neighborhood=str(r.get("neighborhood") or r.get("city") or ""),
            beds=None if r.get("bedrooms") is None else float(r["bedrooms"]),
            baths=None if r.get("bathrooms") is None else float(r["bathrooms"]),
            posted_date=str(r.get("listedDate") or "")[:10]))
    return out


def fetch(cfg, api_key: str, get=_http_get) -> list[Listing]:
    return parse(get(search_url(), api_key))
