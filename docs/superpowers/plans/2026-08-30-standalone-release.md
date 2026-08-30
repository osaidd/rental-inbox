# rental-inbox Standalone Release Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship v1.0.3 with Jersey City coverage, a `--version` flag, verified Bronx/Queens support, 3-OS install CI proving the peer install path, polished docs, and a launch kit — per `docs/superpowers/specs/2026-08-30-standalone-release-design.md`.

**Architecture:** The app is a stdlib-heavy Python package (FastAPI dashboard, SQLite store, polite scrapers). Jersey City becomes the sixth selectable "area" using pseudo borough-digit `"J"` threaded through the existing gates → craigslist-areas → enrichment pipeline; non-NYC geocoding falls back to the keyless US Census geocoder; PATH stations join the vendored station list. Install verification is a new GitHub Actions workflow that runs the README's literal install commands against the published PyPI package on three OSes.

**Tech Stack:** Python ≥3.11, FastAPI + uvicorn (only runtime deps — do not add more), pytest, uv/uvx, GitHub Actions, hatchling.

## Global Constraints

- Runtime dependencies stay exactly `fastapi` + `uvicorn`. Census geocoding uses stdlib `urllib` like GeoSearch does.
- All tests run offline — network functions take an injectable `get` callable; tests inject fixtures.
- NYC-only users must see zero behavior change: Jersey City is opt-in via `boroughs = [... "jersey_city"]`; the default (no `boroughs` key) stays the five boroughs.
- Politeness rules preserved: craigslist fetches stay sequential with the existing `polite_sleep`; one GET per (search, area).
- Server binds `127.0.0.1` only; no telemetry; no LLM anywhere in ranking.
- Target version: **1.0.3**. Repo: `/Users/osaid/Code/rental-inbox-public`, branch `main`, remote `origin` (public).
- Run tests with `uv run pytest -q` from the repo root. Full suite must stay green after every task.
- Commit after every task with the trailer `Co-Authored-By: Claude Fable 5 <noreply@anthropic.com>`.
- Nothing is pushed to GitHub until Task 14's explicit user checkpoint. Nothing is ever posted to LinkedIn by the agent.

---

### Task 1: `--version` flag + un-stale `__version__`

`src/rental_inbox/__init__.py` says `0.1.0` while PyPI is at 1.0.2 — single-source it from package metadata and expose `--version`. Trap: `_normalize_argv` in `cli.py` prepends `serve` when no subcommand is present, which would turn `--version` into `serve --version` and error; it must early-return like `-h/--help` does.

**Files:**
- Modify: `src/rental_inbox/__init__.py` (whole file — it is 1 line today)
- Modify: `src/rental_inbox/cli.py` (`main()` parser at ~line 174, `_normalize_argv` at ~line 164)
- Test: `tests/test_cli.py` (append; keep the file's existing imports)

**Interfaces:**
- Produces: `rental_inbox.__version__: str` (real installed version, e.g. `"1.0.2"`); CLI `--version` action printing `rental-inbox <version>` and exiting 0.

- [ ] **Step 1: Write the failing tests** — append to `tests/test_cli.py` (add `import pytest` / `import rental_inbox` only if not already imported there):

```python
def test_version_flag_prints_package_version(capsys):
    import rental_inbox
    with pytest.raises(SystemExit) as e:
        cli.main(["--version"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    assert out.startswith("rental-inbox ")
    assert rental_inbox.__version__ in out
    assert rental_inbox.__version__ != "0.1.0"   # the stale literal this task deletes
```

(If `tests/test_cli.py` imports the module as something other than `cli`, match its convention — read the file first.)

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_cli.py -q -k version`
Expected: FAIL — argparse error `unrecognized arguments: --version` (exit code 2, not 0).

- [ ] **Step 3: Implement.** Replace the whole of `src/rental_inbox/__init__.py` with:

```python
from importlib.metadata import PackageNotFoundError, version as _pkg_version

try:
    __version__ = _pkg_version("rental-inbox")
except PackageNotFoundError:      # raw checkout without an installed dist
    __version__ = "0+unknown"
```

In `src/rental_inbox/cli.py`: import it — extend the existing relative imports with `from . import __version__` — then in `main()` right after `p = argparse.ArgumentParser(...)` add:

```python
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
```

And in `_normalize_argv`, change the help early-return line

```python
        if tok in ("-h", "--help"):
```

to

```python
        if tok in ("-h", "--help", "--version"):
```

- [ ] **Step 4: Run tests**

Run: `uv run pytest tests/test_cli.py -q`
Expected: all pass (uv sync installs the project, so metadata resolves to the real version).

- [ ] **Step 5: Commit**

```bash
git add src/rental_inbox/__init__.py src/rental_inbox/cli.py tests/test_cli.py
git commit -m "feat: --version flag; __version__ single-sourced from package metadata"
```

---

### Task 2: fix the stale CLI tagline

The parser description says "StreetEasy alert emails → ranked apartment dashboard" — one source. Make it match the pyproject description.

**Files:**
- Modify: `src/rental_inbox/cli.py` (`main()`, the `ArgumentParser(description=...)`)
- Test: `tests/test_cli.py` (append)

- [ ] **Step 1: Write the failing test**

```python
def test_help_names_all_sources(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["--help"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    for word in ("StreetEasy", "Zillow", "Craigslist"):
        assert word in out
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_cli.py -q -k all_sources` — Expected: FAIL (`Zillow` missing).

- [ ] **Step 3: Implement** — set the description to the pyproject string verbatim:

```python
    p = argparse.ArgumentParser(prog="rental-inbox",
                                description="Your StreetEasy & Zillow alert emails + Craigslist, "
                                            "turned into one ranked, mapped NYC apartment dashboard")
```

- [ ] **Step 4: Run** `uv run pytest tests/test_cli.py -q` — Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/rental_inbox/cli.py tests/test_cli.py
git commit -m "fix: CLI description names all sources, matching pyproject"
```

---

### Task 3: geogates — Jersey City as opt-in area `"J"`

Today `ALWAYS_OUT_RE` in `src/rental_inbox/geogates.py` hard-drops anything matching `jersey`. Move that word into a new per-area word entry so it only drops when Jersey City is NOT selected, and extend the always-out list with JC's NJ neighbors (with street-suffix guards: Newark Ave and Kearny Ave are real Jersey City streets, Harrison St is in Tribeca).

**Files:**
- Modify: `src/rental_inbox/geogates.py` (`BOROUGH_DIGIT`, `BOROUGH_WORDS`, `ALWAYS_OUT_RE` — lines 9–19)
- Test: `tests/test_geogates.py` (append)

**Interfaces:**
- Produces: `BOROUGH_DIGIT["jersey_city"] == "J"`; `GeoGates.borough_digits` may contain `"J"`; `BOROUGH_WORDS["J"]` regex (Task 5 reuses it). `outside_geo` needs NO change: JC rows have `bbl=""`, which skips the borough-digit check, and the bounds check already handles a user-drawn box.

- [ ] **Step 1: Write the failing tests** — append to `tests/test_geogates.py` (it already defines `L`, `MN`, `ALL`):

```python
JC = GeoGates(borough_digits=frozenset({"J"}), bounds=None)
MN_JC = GeoGates(borough_digits=frozenset({"1", "J"}), bounds=None)


def test_jersey_city_is_opt_in():
    jc = L(neighborhood="Jersey City")
    assert outside_text(jc, ALL)            # all-NYC config: JC out, as today
    assert outside_text(jc, MN)
    assert not outside_text(jc, JC)         # selected: in
    assert not outside_text(jc, MN_JC)


def test_jc_streets_survive_but_nj_neighbors_never_do():
    assert not outside_text(L(address="340 Newark Ave", neighborhood="Jersey City"), JC)
    assert not outside_text(L(address="12 Kearny Ave", neighborhood="Jersey City"), JC)
    for hood in ("Hoboken", "Newark, NJ", "Bayonne", "Weehawken", "Union City",
                 "West New York", "North Bergen", "Secaucus"):
        assert outside_text(L(neighborhood=hood), JC), hood


def test_new_jersey_ave_brooklyn_not_eaten():
    # 'New Jersey Ave' exists in East New York, Brooklyn — the bare word 'jersey'
    # must not gate it (guarded by the (?!\s+ave) lookahead).
    assert not outside_text(L(address="500 New Jersey Ave", neighborhood="Brooklyn"), ALL)


def test_harrison_st_tribeca_not_eaten():
    assert not outside_text(L(address="40 Harrison St", neighborhood="Tribeca"), ALL)


def test_load_gates_jersey_city(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('[hunt]\nboroughs = ["manhattan", "jersey_city"]\n')
    assert load_gates(p).borough_digits == frozenset({"1", "J"})
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_geogates.py -q` — Expected: the new tests FAIL (JC always out today; `Bayonne` not gated today).

- [ ] **Step 3: Implement** — in `src/rental_inbox/geogates.py` replace the three definitions:

```python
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
```

- [ ] **Step 4: Run the full suite** — `uv run pytest -q` — Expected: ALL pass (the existing `Hoboken NJ` always-out assertion still holds).

- [ ] **Step 5: Commit**

```bash
git add src/rental_inbox/geogates.py tests/test_geogates.py
git commit -m "feat: Jersey City as opt-in area J in the geo gates"
```

---

### Task 4: craigslist — `jsy` subarea with a Jersey-City-only keep filter

`newyork.craigslist.org/search/jsy/apa` is the NYC site's all-of-north-Jersey subarea, so results must be filtered to Jersey City at fetch time or Newark/Paterson would flood the pipeline. Adding `jersey_city` to `AREA_CODE` auto-wires `ingest._craigslist_areas` (it maps `AREA_CODE` names through `BOROUGH_DIGIT` — which Task 3 already extended; keep that order).

**Files:**
- Modify: `src/rental_inbox/hunt/craigslist.py` (`AREA_CODE` ~line 12, `fetch` ~line 44)
- Test: `tests/test_craigslist_areas.py` (append; reuse its `ONE_RESULT_HTML` style)

**Interfaces:**
- Consumes: `geogates.BOROUGH_DIGIT["jersey_city"] == "J"` (Task 3).
- Produces: `AREA_CODE["jersey_city"] == "jsy"`; `fetch(cfg, get=..., areas=("jsy",))` returns only JC-matching listings for the jsy area; `ingest._craigslist_areas(GeoGates(frozenset({"1","J"}), None)) == ("mnh", "jsy")`.

- [ ] **Step 1: Write the failing tests** — append to `tests/test_craigslist_areas.py`:

```python
TWO_NJ_RESULTS_HTML = """
<li class="cl-static-search-result" data-pid="1" title="Sunny 1BR near Grove St">
<a href="https://newyork.craigslist.org/jsy/apa/d/jersey-city-sunny/1.html">
<span class="price">$2,500</span>
<span class="location"> Jersey City </span>
</a>
</li>
<li class="cl-static-search-result" data-pid="2" title="Big 2BR downtown">
<a href="https://newyork.craigslist.org/jsy/apa/d/newark-big/2.html">
<span class="price">$1,800</span>
<span class="location"> Newark </span>
</a>
</li>
"""


def test_jsy_search_url():
    s = Search(name="x", max_price=3000, beds_min=1, beds_max=2, baths_min=1)
    assert "/search/jsy/apa" in craigslist.search_url(s, "jsy")


def test_jsy_fetch_keeps_only_jersey_city(tmp_path):
    cfg = _cfg(tmp_path)
    got = craigslist.fetch(cfg, get=lambda url: TWO_NJ_RESULTS_HTML,
                           sleep=lambda: None, areas=("jsy",))
    locs = {l.neighborhood for l in got}
    assert "Jersey City" in locs and "Newark" not in locs


def test_area_derivation_includes_jsy():
    g = geogates.GeoGates(frozenset({"1", "J"}), None)
    assert ingest._craigslist_areas(g) == ("mnh", "jsy")
    assert ingest._craigslist_areas(geogates.GeoGates(frozenset({"J"}), None)) == ("jsy",)
```

(`Search` import: the file already imports `from rental_inbox.hunt.config import Config, Search`. If `Search` has different required fields, mirror how existing tests in the file construct it.)

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_craigslist_areas.py -q` — Expected: new tests FAIL (`jersey_city` not in `AREA_CODE`).

- [ ] **Step 3: Implement** — in `src/rental_inbox/hunt/craigslist.py`:

```python
# borough -> craigslist "area" code used in the search URL path. jsy is the
# NYC site's ALL-of-north-Jersey subarea — fetch() filters it to Jersey City.
AREA_CODE = {"manhattan": "mnh", "bronx": "brx", "brooklyn": "brk",
             "queens": "que", "staten_island": "stn", "jersey_city": "jsy"}

JC_KEEP_RE = re.compile(r"jersey\s*city|journal square|paulus hook|exchange place"
                        r"|mcginley square|bergen[- ]lafayette", re.I)
```

and in `fetch`, replace the inner loop body:

```python
    for s in cfg.searches:
        for area in areas:
            rows = parse(get(search_url(s, area)), s.name)
            if area == "jsy":   # subarea spans north Jersey; keep JC only
                rows = [r for r in rows
                        if JC_KEEP_RE.search(f"{r.address} {r.neighborhood}")]
            out += rows
            sleep()
```

- [ ] **Step 4: Run the full suite** — `uv run pytest -q` — Expected: ALL pass.

- [ ] **Step 5: Commit**

```bash
git add src/rental_inbox/hunt/craigslist.py tests/test_craigslist_areas.py
git commit -m "feat: craigslist jsy subarea, filtered to Jersey City listings"
```

---

### Task 5: US Census geocoder fallback for Jersey City rows

NYC GeoSearch cannot resolve JC addresses. Add a keyless Census fallback in `geocode.py`, and wire it into `web.enrich()` guarded three ways: only when `"J"` is selected, only for rows whose text reads as JC, and only when the result lands inside a JC sanity box (so "100 Main St" can't resolve to Ohio).

**Files:**
- Modify: `src/rental_inbox/geocode.py` (append)
- Modify: `src/rental_inbox/web.py` (`enrich` ~line 500 and every `enrich(` call site — grep for them: `map_data` ~line 530 and `full_check` ~line 46 if it calls enrich)
- Test: `tests/test_geocode.py`, `tests/test_web.py` (append)

**Interfaces:**
- Consumes: `geogates.BOROUGH_WORDS["J"]` (Task 3), `store.set_coords(id, lat, lng, bbl)`, `store.set_building(id, None)`, `store.mark_geocode_failed(id)` (existing).
- Produces: `geocode.census_geocode(address, get=_http_get) -> dict | None` with keys `lat, lng, bbl(""), label`; `web.enrich(store, limit=MAP_BATCH, gates=None)`; `web._jc_fallback(row) -> dict | None`.

- [ ] **Step 1: Write the failing geocode tests** — append to `tests/test_geocode.py`:

```python
CENSUS_HIT = ('{"result": {"addressMatches": [{"matchedAddress": '
              '"340 NEWARK AVE, JERSEY CITY, NJ, 07302", '
              '"coordinates": {"x": -74.0466, "y": 40.7229}}]}}')
CENSUS_MISS = '{"result": {"addressMatches": []}}'


def test_census_geocode_parses_match():
    full = geocode_mod.census_geocode("340 Newark Ave, Jersey City, NJ",
                                      get=lambda url: CENSUS_HIT)
    assert full == {"lat": 40.7229, "lng": -74.0466, "bbl": "",
                    "label": "340 NEWARK AVE, JERSEY CITY, NJ, 07302"}


def test_census_geocode_no_match_and_bad_json():
    assert geocode_mod.census_geocode("nowhere", get=lambda url: CENSUS_MISS) is None
    assert geocode_mod.census_geocode("x", get=lambda url: "not json") is None
    assert geocode_mod.census_geocode("", get=lambda url: CENSUS_HIT) is None
```

(Match the file's import style — if it does `from rental_inbox import geocode`, use `geocode.census_geocode`; read the header first.)

- [ ] **Step 2: Run to verify failure** — `uv run pytest tests/test_geocode.py -q` — Expected: FAIL, no attribute `census_geocode`.

- [ ] **Step 3: Implement the geocoder** — append to `src/rental_inbox/geocode.py`:

```python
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
```

- [ ] **Step 4: Run** `uv run pytest tests/test_geocode.py -q` — Expected: PASS.

- [ ] **Step 5: Write the failing web tests** — append to `tests/test_web.py` (mirror its existing fixture style for building a `Store`; the point is unit-testing `_jc_fallback` and the gates threading):

```python
def test_jc_fallback_accepts_only_in_box(monkeypatch):
    row = {"address": "340 Newark Ave", "neighborhood": "Jersey City"}
    monkeypatch.setattr(web, "census_geocode",
                        lambda a: {"lat": 40.7229, "lng": -74.0466, "bbl": "", "label": ""})
    assert web._jc_fallback(row)["lat"] == 40.7229
    # a census hit OUTSIDE the JC sanity box is rejected (wrong Newark Ave)
    monkeypatch.setattr(web, "census_geocode",
                        lambda a: {"lat": 39.95, "lng": -75.16, "bbl": "", "label": ""})
    assert web._jc_fallback(row) is None


def test_jc_fallback_ignores_non_jc_rows(monkeypatch):
    called = []
    monkeypatch.setattr(web, "census_geocode", lambda a: called.append(a))
    assert web._jc_fallback({"address": "200 W 38 St", "neighborhood": "Hell's Kitchen"}) is None
    assert called == []           # census never contacted for NYC-looking rows


def test_jc_fallback_appends_city_suffix(monkeypatch):
    seen = {}
    def fake(addr):
        seen["addr"] = addr
        return {"lat": 40.7229, "lng": -74.0466, "bbl": "", "label": ""}
    monkeypatch.setattr(web, "census_geocode", fake)
    web._jc_fallback({"address": "340 Newark Ave", "neighborhood": "Jersey City"})
    assert seen["addr"].endswith(", Jersey City, NJ")
```

- [ ] **Step 6: Run to verify failure** — `uv run pytest tests/test_web.py -q -k jc_fallback` — Expected: FAIL, no `_jc_fallback`.

- [ ] **Step 7: Implement the web wiring** — in `src/rental_inbox/web.py`: extend the geocode import line to `from .geocode import geocode, geocode_full, census_geocode` (and `import re` if the module lacks it), then add above `enrich`:

```python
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
```

Change `enrich`'s signature to `def enrich(store: Store, limit: int = MAP_BATCH, gates=None) -> int:` and its first loop to:

```python
    for row in store.needs_geocode()[:limit]:
        full = geocode_full(row["address"])
        if not full and gates is not None and "J" in gates.borough_digits:
            full = _jc_fallback(row)
        if full:
            store.set_coords(row["id"], full["lat"], full["lng"], full["bbl"])
            if not full["bbl"]:
                store.set_building(row["id"], None)   # no tax lot → nothing to look up
        else:
            store.mark_geocode_failed(row["id"])
```

Then `grep -n "enrich(" src/rental_inbox/web.py` and pass gates at every call site — in `map_data` use `pending = enrich(store, gates=_gates())`; if `full_check` calls `enrich`, thread the same gates it already loads (it has the cfg path).

- [ ] **Step 8: Run the full suite** — `uv run pytest -q` — Expected: ALL pass.

- [ ] **Step 9: Commit**

```bash
git add src/rental_inbox/geocode.py src/rental_inbox/web.py tests/test_geocode.py tests/test_web.py
git commit -m "feat: census geocoder fallback for Jersey City rows (boxed, opt-in)"
```

---

### Task 6: PATH stations in the vendored station list

`stations.json` is `{"source": "...", "stations": [{"name","lines","lat","lng"}, ...]}` on one line. Add the four JC-side PATH stations ONLY — adding Manhattan PATH stops would change existing NYC users' nearest-station results.

**Files:**
- Modify: `src/rental_inbox/stations.json`
- Test: `tests/test_metro.py` (append)

- [ ] **Step 1: Write the failing tests**

```python
def test_jersey_city_nearest_is_path():
    name, lines, walk = metro.nearest(40.7195, -74.0435)   # Grove St area
    assert lines == "PATH"
    assert "Grove" in name
    assert walk < 5


def test_manhattan_nearest_still_subway():
    _, lines, _ = metro.nearest(40.7484, -73.9857)          # Herald Sq area
    assert "PATH" not in lines
```

- [ ] **Step 2: Run to verify failure** — `uv run pytest tests/test_metro.py -q` — Expected: new JC test FAILS (nearest is some Manhattan MTA station, far walk).

- [ ] **Step 3: Implement** — run this from the repo root (keeps the one-line JSON format and amends the source note):

```bash
python3 - << 'EOF'
import json, pathlib
p = pathlib.Path("src/rental_inbox/stations.json")
d = json.loads(p.read_text())
path_stations = [
    {"name": "Journal Square", "lines": "PATH", "lat": 40.73468, "lng": -74.06251},
    {"name": "Grove St",       "lines": "PATH", "lat": 40.71941, "lng": -74.04305},
    {"name": "Exchange Pl",    "lines": "PATH", "lat": 40.71624, "lng": -74.03284},
    {"name": "Newport",        "lines": "PATH", "lat": 40.72699, "lng": -74.03383},
]
have = {s["name"] for s in d["stations"]}
d["stations"] += [s for s in path_stations if s["name"] not in have]
d["source"] += " + PATH JC-side stations (added 2026-08-30)"
p.write_text(json.dumps(d, separators=(",", ":")))
EOF
```

- [ ] **Step 4: Run** `uv run pytest tests/test_metro.py -q` — Expected: PASS. (`metro._stations` is `lru_cache`d per process; a fresh pytest run reads the new file.)

- [ ] **Step 5: Commit**

```bash
git add src/rental_inbox/stations.json tests/test_metro.py
git commit -m "feat: JC-side PATH stations so nearest-transit works in Jersey City"
```

---

### Task 7: wizard/settings UI + config surface for Jersey City

`configwrite.py` round-trips `boroughs` verbatim, so no Python change is needed there — prove it with a test. The UI list and the example config comments do need the new area.

**Files:**
- Modify: `src/rental_inbox/static/app.js` (`WIZ_BOROS` at ~line 462; then `grep -n "borough\|staten" src/rental_inbox/static/app.js` for any OTHER hardcoded area list — the Settings page may have its own — and extend those identically)
- Modify: `config.example.toml` AND `src/rental_inbox/config.example.toml` (they are two copies — `grep -rn "staten_island"` finds both; keep them identical)
- Test: `tests/test_configwrite.py` (append)

- [ ] **Step 1: Write the failing round-trip test**

```python
def test_jersey_city_roundtrip(tmp_path):
    from rental_inbox import geogates
    p = tmp_path / "config.toml"
    configwrite.write_config(p, {"gmail": "x@gmail.com", "searches": [],
                                 "boroughs": ["manhattan", "jersey_city"]})
    assert configwrite.read_settings(p)["boroughs"] == ["manhattan", "jersey_city"]
    assert geogates.load_gates(p).borough_digits == frozenset({"1", "J"})
```

(Match the file's existing import of `configwrite`.)

- [ ] **Step 2: Run it** — `uv run pytest tests/test_configwrite.py -q -k jersey` — Expected: PASS already (verbatim round-trip). If it fails, there is validation to extend — find it with `grep -n "boroughs" src/rental_inbox/web.py src/rental_inbox/configwrite.py` and allow `jersey_city`.

- [ ] **Step 3: Update the UI list(s)** — in `src/rental_inbox/static/app.js`:

```javascript
const WIZ_BOROS = [["manhattan","Manhattan"],["brooklyn","Brooklyn"],["queens","Queens"],
                   ["bronx","Bronx"],["staten_island","Staten Island"],
                   ["jersey_city","Jersey City"]];
```

Apply the same addition to any second area list the grep from **Files** found. If nearby wizard copy says "boroughs", change that visible label to "Areas" (Jersey City is not a borough).

- [ ] **Step 4: Update both `config.example.toml` copies** — the geography comment becomes:

```toml
# Geography: which areas to keep. Everything else is auto-archived.
# boroughs = ["manhattan"]  # any of: manhattan bronx brooklyn queens staten_island jersey_city
```

(The key stays `boroughs` for config compatibility; the comment names all six values.)

- [ ] **Step 5: Run the full suite** — `uv run pytest -q` — Expected: ALL pass.

- [ ] **Step 6: Commit**

```bash
git add src/rental_inbox/static/app.js config.example.toml src/rental_inbox/config.example.toml tests/test_configwrite.py
git commit -m "feat: Jersey City selectable in wizard/settings + example config"
```

---

### Task 8: one Jersey City row in the demo

Peers should SEE the coverage. `demo.py`'s `ANCHORS` drives `ANCHORS[i % len(ANCHORS)]`, so appending a 13th anchor redistributes which neighborhood each of the 40 rows gets — check `tests/test_demo.py` for assertions pinned to specific neighborhoods/indices and update them to assert on the new distribution's actual values (the INTENT to preserve: 40 rows total, ≥1 saved row, ≥1 price-drop row, and now ≥1 Jersey City row).

**Files:**
- Modify: `src/rental_inbox/demo.py` (`ANCHORS`)
- Test: `tests/test_demo.py`

- [ ] **Step 1: Write the failing test**

```python
def test_demo_includes_jersey_city():
    hoods = {l["neighborhood"] for l in demo.LISTINGS}
    assert "Jersey City" in hoods
```

- [ ] **Step 2: Run** — `uv run pytest tests/test_demo.py -q` — Expected: new test FAILS.

- [ ] **Step 3: Implement** — append to `ANCHORS` in `src/rental_inbox/demo.py`:

```python
    ("Jersey City",        40.721, -74.043, lambda i: f"{100 + i * 4} Grove St"),
```

- [ ] **Step 4: Run** — `uv run pytest tests/test_demo.py -q`; if pre-existing assertions pinned old neighborhood positions, update those pins to the new modulo-13 layout. Then `uv run pytest -q` — ALL pass.

- [ ] **Step 5: Commit**

```bash
git add src/rental_inbox/demo.py tests/test_demo.py
git commit -m "feat: Jersey City listing in the demo seed"
```

---

### Task 9: end-to-end JC ingest test + Bronx/Queens verification tests

Prove the whole JC path through `ingest_listings`, and pin Bronx/Queens behavior (already supported — these tests make that a guarantee instead of a belief).

**Files:**
- Test: `tests/test_jersey_city.py` (create)

**Interfaces:**
- Consumes: `ingest.ingest_listings(cfg, store, listings, gates=...)`, `geogates.GeoGates`, `Listing` model, `Store` (in-memory via `tmp_path` db — copy the construction pattern from `tests/test_ingest.py`).

- [ ] **Step 1: Write the tests** — create `tests/test_jersey_city.py` (read `tests/test_ingest.py` FIRST and mirror exactly how it builds `Config`/`Store`/`Listing`; the assertions below are the contract):

```python
"""Jersey City end-to-end: gates + ingest. Bronx/Queens verification pins.
Mirror test_ingest.py's Config/Store construction."""
from rental_inbox import geogates, ingest
from rental_inbox.models import Listing

JC_GATES = geogates.GeoGates(frozenset({"J"}), None)
BQ_GATES = geogates.GeoGates(frozenset({"2", "4"}), None)


def _listing(address, neighborhood, price=2500):
    return Listing(url="", source="test", search_type="", price=price,
                   address=address, neighborhood=neighborhood, beds=1.0, baths=1.0)


def test_jc_selected_keeps_jc_drops_rest(cfg, store):
    stats = ingest.ingest_listings(cfg, store, [
        _listing("340 Newark Ave", "Jersey City"),
        _listing("1 Center St", "Newark, NJ"),
        _listing("200 W 38 St", "Hell's Kitchen, Manhattan"),
    ], gates=JC_GATES)
    assert stats["new"] == 1
    assert stats["skipped"] == 2


def test_bronx_queens_selected_keep_their_listings(cfg, store):
    stats = ingest.ingest_listings(cfg, store, [
        _listing("100 E Fordham Rd", "Fordham, Bronx"),
        _listing("30-10 36th Ave", "Astoria, Queens"),
        _listing("200 Bedford Ave", "Williamsburg, Brooklyn"),
    ], gates=BQ_GATES)
    assert stats["new"] == 2
    assert stats["skipped"] == 1


def test_bronx_queens_craigslist_areas():
    assert ingest._craigslist_areas(BQ_GATES) == ("brx", "que")
```

(`cfg`/`store` as fixtures or inline construction — whichever `test_ingest.py` does; the cfg must contain a `[[search]]` that a 1-bed $2500 listing matches, e.g. the example config's `one_two_br`.)

- [ ] **Step 2: Run** — `uv run pytest tests/test_jersey_city.py -q` — Expected: PASS if Tasks 3–4 are correct (this task is verification; a failure here is a real bug in an earlier task — fix it there, not here).

- [ ] **Step 3: Run the full suite** — `uv run pytest -q` — ALL pass.

- [ ] **Step 4: Commit**

```bash
git add tests/test_jersey_city.py
git commit -m "test: JC end-to-end ingest + Bronx/Queens verification pins"
```

---

### Task 10: README + docs coverage updates + `docs/customize.md`

**Files:**
- Modify: `README.md`
- Create: `docs/customize.md`

- [ ] **Step 1: README edits** (verbatim replacements):

1. The tagline under the title gains JC: `Your StreetEasy & Zillow alert emails + Craigslist, turned into one ranked, mapped apartment dashboard for NYC + Jersey City.`
2. Quickstart wizard sentence: change `tick the boroughs you want` to `tick the areas you want (the five boroughs + Jersey City)`.
3. FAQ **"Does it work outside NYC?"** — replace the answer body with:

```markdown
NYC and Jersey City. JC is opt-in (tick it in the wizard) and honest about its
data: StreetEasy doesn't list New Jersey, so JC rows come from your Zillow
alerts and Craigslist; building facts (elevator/walk-up, floors, year built)
come from NYC's PLUTO data, which stops at the Hudson, so those stay blank for
JC; nearest-transit uses the JC PATH stations. Anywhere else: no — the
enrichment is NYC open data. The email parsers, dedupe and scoring are
city-agnostic, so a port is a real possibility — see
[docs/superpowers/specs/2026-08-30-city-port-design.md](docs/superpowers/specs/2026-08-30-city-port-design.md). PRs welcome.
```

4. In **Features**, the "Geography you draw" bullet: `borough checkboxes` → `area checkboxes (five boroughs + Jersey City)`.
5. In **How it works**, Craigslist paragraph: after `per borough you've selected in the wizard` add `(Jersey City rides the NYC site's New Jersey subarea, filtered to JC listings)`.
6. Under the Development doc list, add: `- Make it yours (searches, areas, scoring, plugins): [docs/customize.md](docs/customize.md)`.

- [ ] **Step 2: Create `docs/customize.md`** with these sections, each verified against the code before writing (this doc must only state what `config.example.toml`, `configwrite.py`, `geogates.py`, `score.py` actually do — read them and correct any drift): **Searches** (`[[search]]` rows: name/max_price/beds_min/beds_max/baths_min; first-match filing); **Areas** (`boroughs` list incl. `jersey_city`, `bounds` box, what auto-archive means, restorable); **Scoring** (`[areas] tier1/tier2` neighborhood tiers, `no_fee_preferred`, `move_in` window — pull the exact rules from `hunt/score.py`); **Sources** (`[sources]` toggles, `new_per_check` cap, RentCast key, JC source honesty); **Plugins** (link `docs/plugins.md`); **Second instances** (`--home`); **Cadence** (`check_every_minutes`, `rental-inbox pull` + cron). Keep it under ~120 lines, same voice as the README.

- [ ] **Step 3: Verify docs claims** — `uv run pytest -q` still green (no code changed); reread the two edited files once for stale wording.

- [ ] **Step 4: Commit**

```bash
git add README.md docs/customize.md
git commit -m "docs: JC coverage honesty + Make-it-yours customization guide"
```

---

### Task 11: install CI — the 3-OS proof

**Files:**
- Create: `.github/workflows/install.yml`
- Modify: `README.md` (badge line)

- [ ] **Step 1: Create `.github/workflows/install.yml`:**

```yaml
name: install
# Proves the README's literal install path against the PUBLISHED PyPI package
# on all three OSes — the "works on their screen" guarantee.
on:
  schedule:
    - cron: "0 14 * * 1"        # weekly: catches uv/PyPI/dependency drift
  workflow_dispatch:
    inputs:
      expect_version:
        description: "fail unless --version reports exactly this (blank = any)"
        required: false
        default: ""
  workflow_run:
    workflows: ["publish"]
    types: [completed]

jobs:
  install:
    if: ${{ github.event_name != 'workflow_run' || github.event.workflow_run.conclusion == 'success' }}
    strategy:
      fail-fast: false
      matrix:
        os: [ubuntu-latest, macos-latest, windows-latest]
    runs-on: ${{ matrix.os }}
    steps:
      - name: Install uv (README command, POSIX)
        if: runner.os != 'Windows'
        run: curl -LsSf https://astral.sh/uv/install.sh | sh
      - name: Install uv (README command, Windows)
        if: runner.os == 'Windows'
        shell: powershell
        run: powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
      - name: Resolve expected version
        id: ver
        shell: bash
        run: |
          EXPECT="${{ github.event.inputs.expect_version }}"
          if [ "${{ github.event_name }}" = "workflow_run" ]; then
            # publish runs on tag pushes; head_branch carries the tag, e.g. v1.0.3
            EXPECT="${{ github.event.workflow_run.head_branch }}"
            EXPECT="${EXPECT#v}"
          fi
          echo "expect=$EXPECT" >> "$GITHUB_OUTPUT"
      - name: Wait until the expected version is installable, then check --version
        shell: bash
        run: |
          UVX="$HOME/.local/bin/uvx"
          EXPECT="${{ steps.ver.outputs.expect }}"
          for i in $(seq 1 20); do
            GOT="$("$UVX" --no-cache rental-inbox --version 2>/dev/null || true)"
            echo "attempt $i: $GOT"
            if [ -n "$GOT" ] && { [ -z "$EXPECT" ] || echo "$GOT" | grep -qF "$EXPECT"; }; then
              exit 0
            fi
            sleep 30
          done
          echo "never saw expected version '$EXPECT'"; exit 1
      - name: Boot the demo dashboard and assert it serves listings
        shell: bash
        run: |
          UVX="$HOME/.local/bin/uvx"
          "$UVX" rental-inbox --demo --no-browser --port 8501 &
          for i in $(seq 1 45); do
            curl -fsS http://127.0.0.1:8501/ >/dev/null 2>&1 && break
            sleep 2
          done
          curl -fsS http://127.0.0.1:8501/ >/dev/null
          python3 - << 'EOF'
          import json, urllib.request
          data = json.load(urllib.request.urlopen("http://127.0.0.1:8501/api/listings"))
          listings = data["listings"] if isinstance(data, dict) else data
          assert len(listings) >= 1, "demo served zero listings"
          print(f"OK: {len(listings)} demo listings")
          EOF
```

Notes for the implementer: uv's Windows installer also lands in `%USERPROFILE%\.local\bin`, reachable as `$HOME/.local/bin/uvx` from the runner's git-bash — the `shell: bash` harness steps are identical across OSes on purpose; only the two install steps are OS-literal from the README. `--version` exists from 1.0.2's successor onward, so the version step tolerates failure until a `GOT` appears.

- [ ] **Step 2: Validate the YAML** — `uvx --from yamllint yamllint -d relaxed .github/workflows/install.yml` (or `python3 -c "import yaml,sys; yaml.safe_load(open('.github/workflows/install.yml'))"` — PyYAML is fine for syntax). Expected: no errors.

- [ ] **Step 3: Add the badge** — in `README.md` after the tests badge line:

```markdown
[![install · 3 OS](https://github.com/osaidd/rental-inbox/actions/workflows/install.yml/badge.svg)](https://github.com/osaidd/rental-inbox/actions/workflows/install.yml)
```

- [ ] **Step 4: Commit**

```bash
git add .github/workflows/install.yml README.md
git commit -m "ci: 3-OS install workflow — README-literal install against PyPI"
```

(The workflow can only RUN after Task 14 pushes; its first green run is a Task 14 gate.)

---

### Task 12: fresh-eyes audit (browser walkthrough + copy fixes)

Simulate the naive peer on this machine. Everything observed gets logged to `/private/tmp/claude-501/-Users-osaid-Desktop/92a863cc-74e8-45c0-875e-99abfc0957f6/scratchpad/audit-findings.md`; copy/docs-level findings are fixed in this task, anything structural is only reported to Osaid.

- [ ] **Step 1: Scratch-instance boot** — `uv run rental-inbox serve --home /tmp/ri-audit --no-browser --port 8601` (background). Open `http://127.0.0.1:8601` in the Browser pane. Screenshot every wizard step to the scratchpad.
- [ ] **Step 2: Wizard paths** — walk all four steps: (a) Gmail SKIP path end-to-end; (b) Gmail with a deliberately wrong app password — the error must name the fix (app password ≠ Google password, needs 2-Step, link, and the skip fallback); (c) areas step — verify the six checkboxes incl. Jersey City and that the visible label says Areas, draw a map rectangle; (d) searches step, then Start hunting — with an unconfigured/empty inbox the banner must read as "alert-setup issue, not app issue" (README promises this).
- [ ] **Step 3: Demo UX** — `uv run rental-inbox --demo --no-browser --port 8602`; verify DEMO badge, a Jersey City row present, its nearest station shows PATH, price-drop badges, save/archive/CSV export, map pins across boroughs + JC.
- [ ] **Step 4: Plugin path** — copy `_template.py` in `/tmp/ri-audit/sources/` to `mysite.py`, un-comment its example fetch, run `uv run rental-inbox pull --home /tmp/ri-audit`, confirm its listing lands; then make it raise and confirm the check survives with the stderr note.
- [ ] **Step 5: Docs verbatim pass** — follow README + `docs/mac-app.md` + `docs/plugins.md` command by command in a clean shell; every command must run as printed (or get fixed). Check `uninstall` instructions actually remove everything they claim.
- [ ] **Step 6: Fix + record** — apply all copy/docs fixes found; append every finding (fixed or structural) to the scratchpad audit log; kill the two audit servers.
- [ ] **Step 7: Run** `uv run pytest -q` — ALL pass. **Commit** whatever was fixed:

```bash
git add -A && git commit -m "fix: fresh-eyes audit copy + docs corrections"
```

---

### Task 13: city-agnostic port design doc (design only — no code)

**Files:**
- Create: `docs/superpowers/specs/2026-08-30-city-port-design.md`

- [ ] **Step 1: Write the doc** (~80–120 lines) with exactly these sections, grounded by reading the named modules first: **What is already city-agnostic** (email parsers in `sources/`, dedupe in `store.py`, scoring in `hunt/score.py`, the whole dashboard); **The NYC seams** — geocoder (`geocode.py`: GeoSearch+Census today → propose a `geocode_for(address, city_profile)` seam), building facts (`building.py`: PLUTO by BBL → optional per-city provider, absent = blank), transit (`stations.json` → per-city station file), areas (`geogates.py`: borough digits + word lists → a `CityProfile` dataclass holding area names, word regexes, always-out list, craigslist site+subareas), craigslist base URL (`hunt/craigslist.py`: `newyork.craigslist.org` hardcoded); **What Jersey City taught** (opt-in areas work; fallback geocoder + sanity box works; honesty-about-missing-data works); **Suggested PR series** (1: extract CityProfile with NYC as the only profile, zero behavior change; 2: config `city = "nyc"` selector; 3: second profile as proof, e.g. Boston/Chicago); **Non-goals** (no LLM, no browser automation, blocked-means-blocked stays).
- [ ] **Step 2: Commit**

```bash
git add docs/superpowers/specs/2026-08-30-city-port-design.md
git commit -m "docs: city-agnostic port design (follow-up, not built)"
```

---

### Task 14: release v1.0.3 — ⛔ USER CHECKPOINT before push

- [ ] **Step 1: Bump** — `pyproject.toml` version to `1.0.3`. Run `uv run pytest -q` — ALL pass (`__version__` picks it up after `uv sync`; run `uv sync` first).
- [ ] **Step 2: Commit**

```bash
git add pyproject.toml
git commit -m "release: v1.0.3 — Jersey City coverage, --version, install CI"
```

- [ ] **Step 3: ⛔ STOP — ask Osaid** to confirm pushing `main` + tag `v1.0.3` to the public repo (this publishes the spec/plan docs AND triggers the PyPI release). Do not proceed without an explicit yes in chat.
- [ ] **Step 4: Push + tag** — `git push origin main && git tag v1.0.3 && git push origin v1.0.3`.
- [ ] **Step 5: Watch publish** — `gh run watch` (or `gh run list --workflow=publish --limit 1` until success). Expected: publish green; `https://pypi.org/pypi/rental-inbox/json` shows 1.0.3.
- [ ] **Step 6: Install CI green** — the `workflow_run` trigger fires automatically; also `gh workflow run install.yml -f expect_version=1.0.3`. Wait for all three OS jobs green: `gh run list --workflow=install --limit 2`. If Windows fails, fix the workflow (not the app) and re-dispatch until green — this gate is the point of the project.
- [ ] **Step 7: Verify the badge** renders on the GitHub README.

---

### Task 15: launch kit (outside the repo) + peer-beta script

**Files (all OUTSIDE the repo — never committed):**
- Create: `/Users/osaid/Desktop/rental-inbox-launch/linkedin-post-drafts.md`
- Create: `/Users/osaid/Desktop/rental-inbox-launch/peer-beta-script.md`

- [ ] **Step 1: Write `linkedin-post-drafts.md`** with: (a) THREE post drafts — Draft 1 "the problem story" (apartment hunting via 40 alert emails/day → built one ranked dashboard; ends with the two-line install), Draft 2 "the engineering-ethics angle" (StreetEasy/Zillow 403 scrapers; instead of fingerprint evasion it reads your own alert emails — blocked means blocked; what that taught about respectful engineering), Draft 3 "the ship story" (from personal script to PyPI package: tests on 2 Pythons, install proven on 3 OSes by CI, demo mode, plugin API). Each draft ≤180 words, first line is the hook, no hashtags walls (≤3), written in Osaid's plain voice — no "thrilled to announce". (b) Asset guidance: attach `docs/demo.gif` (or a fresh 30s screen recording — table sort → map → JC row → price-drop badge), alt text included. (c) Mechanics: put the GitHub link in the FIRST COMMENT (LinkedIn downranks external links in the body), post Tue–Thu morning US-East, reply to every comment in the first 2 hours. (d) Comments crib sheet — short answers for: "Is giving it a Gmail password safe?" (app password, revocable, local-only, mode-600, link to README FAQ), "Why not scrape?" (403 = no; email = the sanctioned channel), "Does it work in <city>?" (NYC+JC today; port design doc exists, PRs welcome), "Why no AI?" (deterministic scoring is auditable; an LLM adds latency+cost+non-reproducibility to a ranking that four rules solve).
- [ ] **Step 2: Write `peer-beta-script.md`**: pre-call setup (peer needs: a laptop, 10 minutes, optionally a Gmail app password — NOT required); the script (send them ONLY the README link; they share screen; they follow the Quickstart with zero coaching; you stay silent and note every hesitation with a timestamp); what to watch (where they pause >10s, what they read twice, whether the wizard's Gmail step scares them, whether they find demo mode); the three questions after ("What almost made you give up?", "What would you change before showing your own friends?", "Would you actually use this — why/why not?"); after the call (file findings, fix, THEN post).
- [ ] **Step 3: Send both files to Osaid** with SendUserFile and mark the plan complete.

---

## Execution order & dependencies

Tasks 1–2 (quick wins) → 3 → 4 → 5 → 6 → 7 → 8 → 9 (JC chain, strictly in order) → 10 (docs) → 11 (CI file) → 12 (audit) → 13 (port doc) → 14 (⛔ release checkpoint) → 15 (launch kit). Task 14 blocks on ALL prior tasks; Task 15's drafts cite the 3-OS badge, so it follows 14.
