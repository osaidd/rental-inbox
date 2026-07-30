"""Fetch a Craigslist LISTING page (craigslist doesn't block us) to learn what
the search cards omit: beds/baths and availability. Called only for listings
that survived the per-check cap, so it's a handful of polite requests."""
import re
from datetime import date

from ..hunt import http

BR_RE = re.compile(r'attr important[^>]*>\s*([\d.]+)\s*BR\s*/\s*([\d.]+)\s*Ba', re.S | re.I)
AVAIL_NOW_RE = re.compile(r'available now', re.I)
AVAIL_DATE_RE = re.compile(r'data-date="(\d{4}-\d{2}-\d{2})"')
AVAIL_TEXT_RE = re.compile(r'available\s+([a-z]{3})[a-z]*\s+(\d{1,2})', re.I)
MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def parse(html: str, today: date | None = None) -> dict:
    """Extract {'beds','baths','available_date'} — any field may be None/''."""
    today = today or date.today()
    out = {"beds": None, "baths": None, "available_date": ""}
    m = BR_RE.search(html)
    if m:
        out["beds"] = float(m.group(1))
        out["baths"] = float(m.group(2))
    d = AVAIL_DATE_RE.search(html)
    if d:
        out["available_date"] = d.group(1)
    elif AVAIL_NOW_RE.search(html):
        out["available_date"] = today.isoformat()
    else:
        t = AVAIL_TEXT_RE.search(html)
        if t and t.group(1).lower()[:3] in MONTHS:
            mo, day = MONTHS[t.group(1).lower()[:3]], int(t.group(2))
            year = today.year + (1 if mo < today.month else 0)
            try:
                out["available_date"] = date(year, mo, day).isoformat()
            except ValueError:
                pass
    return out


def fetch_detail(url: str, get=http.get) -> dict | None:
    """None on any failure — detail is a bonus, never a blocker."""
    if not url:
        return None
    try:
        return parse(get(url))
    except Exception:  # noqa: BLE001
        return None
