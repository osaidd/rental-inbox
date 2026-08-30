"""Config-driven geography gates. BBL first digit: 1=Manhattan 2=Bronx
3=Brooklyn 4=Queens 5=Staten Island. bounds = (south, west, north, east);
None entries are open edges (legacy max_lat migration uses north only)."""
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

BOROUGH_DIGIT = {"manhattan": "1", "bronx": "2", "brooklyn": "3",
                 "queens": "4", "staten_island": "5", "jersey_city": "J"}
# neighborhood keywords used for the cheap text pre-screen, per area
BOROUGH_WORDS = {
    "2": r"bronx|riverdale|fordham",
    "3": r"brooklyn|williamsburg|greenpoint|bushwick|flatbush|park slope|bed[- ]?stuy|crown heights",
    "4": r"queens|astoria|long island city|\blic\b|flushing|ridgewood|jackson heights",
    "5": r"staten island",
    "1": r"manhattan|harlem|midtown|village|soho|tribeca",
    # "jersey" guarded so 'New Jersey Ave' (Brooklyn) / 'Jersey Ave' (JC) never
    # trip the word screen; JC-unique landmarks carry the rest.
    "J": r"\bjersey\b(?!\s+ave)|journal square|paulus hook|exchange place"
         r"|mcginley square|bergen[- ]lafayette",
}
# Places that are never in scope regardless of selected areas. Street-suffix
# guards: Newark Ave + Kearny Ave are Jersey City streets, Harrison St is
# Tribeca — the town names must not eat the streets.
ALWAYS_OUT_RE = re.compile(
    r"\b(hoboken|yonkers|new rochelle|long island(?! city)"
    r"|bayonne|weehawken|west new york|north bergen|union city|guttenberg|secaucus"
    r"|newark(?!\s+av)|kearny(?!\s+av)|harrison(?!\s+(st|av)))\b", re.I)


@dataclass(frozen=True)
class GeoGates:
    borough_digits: frozenset
    bounds: tuple | None   # (south, west, north, east); entries may be None


def load_gates(path) -> GeoGates:
    hunt = tomllib.loads(Path(path).read_text(encoding="utf-8")).get("hunt", {})
    if "boroughs" in hunt:
        digits = frozenset(BOROUGH_DIGIT[b] for b in hunt["boroughs"] if b in BOROUGH_DIGIT)
    elif "max_lat" in hunt:            # legacy Osaid config: Manhattan-only
        digits = frozenset({"1"})
    else:
        digits = frozenset("12345")    # public default: all of NYC
    bounds = None
    if "bounds" in hunt and len(hunt["bounds"]) == 4:
        bounds = tuple(float(x) for x in hunt["bounds"])
    elif "max_lat" in hunt:
        bounds = (None, None, float(hunt["max_lat"]), None)
    return GeoGates(digits or frozenset("12345"), bounds)


def outside_text(listing, gates: GeoGates) -> bool:
    hay = f"{getattr(listing, 'address', '')} {getattr(listing, 'neighborhood', '')}"
    if ALWAYS_OUT_RE.search(hay):
        return True
    out_words = [BOROUGH_WORDS[d] for d in BOROUGH_WORDS if d not in gates.borough_digits]
    return bool(out_words) and bool(re.search("|".join(out_words), hay, re.I))


def outside_geo(bbl, lat, lng, gates: GeoGates):
    if bbl and str(bbl)[0] not in gates.borough_digits:
        return "outside selected boroughs"
    if gates.bounds and lat is not None:
        s, w, n, e = gates.bounds
        if (s is not None and lat < s) or (n is not None and lat > n) \
           or (lng is not None and w is not None and lng < w) \
           or (lng is not None and e is not None and lng > e):
            return "outside the drawn area"
    return None
