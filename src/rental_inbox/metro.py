"""Nearest subway station — pure math over the vendored MTA stations list
(stations.json, source + fetch date recorded inside). No network at runtime."""
import json
import math
from functools import lru_cache
from pathlib import Path

WALK_M_PER_MIN = 80  # brisk city walking pace


@lru_cache(maxsize=1)
def _stations() -> list[dict]:
    data = json.loads((Path(__file__).parent / "stations.json").read_text(encoding="utf-8"))
    return data["stations"]


def haversine_m(lat1, lng1, lat2, lng2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearest(lat: float, lng: float):
    """(station_name, lines, walk_minutes) for the closest station, or None."""
    if lat is None or lng is None:
        return None
    best, best_d = None, float("inf")
    for s in _stations():
        d = haversine_m(lat, lng, s["lat"], s["lng"])
        if d < best_d:
            best, best_d = s, d
    if not best:
        return None
    return (best["name"], best["lines"], round(best_d / WALK_M_PER_MIN, 1))
