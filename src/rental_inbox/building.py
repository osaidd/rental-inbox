"""Building facts from NYC PLUTO (keyless Socrata API), looked up by BBL.

The DOF building class encodes what listings never tell you:
  A*/B*  = 1-2 family houses            C* = walk-up apartments (no elevator)
  D*     = elevator apartment buildings R* = condominiums (R4 = unit in
  S*     = mixed store+residence               elevator building)
Helpers return True/False/None — None means "class doesn't say", and the UI
shows nothing rather than guessing."""
import json
import urllib.parse
import urllib.request

PLUTO = "https://data.cityofnewyork.us/resource/64uk-42ks.json"
UA = "rental-inbox/1.0 (personal apartment search)"


def _http_get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read().decode("utf-8", "replace")


def is_condo(bldgclass: str):
    if not bldgclass:
        return None
    return bldgclass[0].upper() == "R"


def has_elevator(bldgclass: str):
    if not bldgclass:
        return None
    c = bldgclass.upper()
    if c[0] == "D" or c == "R4":
        return True
    if c[0] in ("A", "B", "C", "S") or c in ("R1", "R2", "R3"):
        return False
    return None


def lookup(bbl: str, get=_http_get):
    """PLUTO facts for a tax lot: {'bldg_class','floors','units','year_built'}
    or None. Never raises — enrichment must survive outages."""
    if not bbl:
        return None
    q = urllib.parse.urlencode({"bbl": bbl, "$select": "bldgclass,numfloors,unitsres,yearbuilt"})
    try:
        rows = json.loads(get(f"{PLUTO}?{q}"))
    except (OSError, ValueError):
        return None
    if not rows or not isinstance(rows, list):
        return None
    r = rows[0]

    def _int(v):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return None

    return {"bldg_class": str(r.get("bldgclass") or ""),
            "floors": _int(r.get("numfloors")),
            "units": _int(r.get("unitsres")),
            "year_built": _int(r.get("yearbuilt"))}
