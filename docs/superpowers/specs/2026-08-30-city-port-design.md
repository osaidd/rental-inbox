# Porting rental-inbox to another city — design

2026-08-30 · design only, nothing built — the shape a port should take so the PRs
stay small and reviewable, written right after Jersey City shipped as the first
non-NYC area. The pipeline (parse, dedupe, filter, score, show) never mentions a
city; what is NYC is a few *enrichment* and *geography* choices, in five files.

## What is already city-agnostic

- **The email parsers** (`sources/streeteasy.py`, `sources/zillow.py`) anchor on
  each sender's card markup, not geography — StreetEasy's `ListingCard-*` CSS
  suffixes, Zillow's `mw504 w100p dmBorderGray500` table. One exception, one
  line: `ADDR_RE` (`sources/zillow.py:19`) demands the address end `, New York,
  NY`. Widen it and neither parser cares where a listing is.
- **Dedupe** (`store.py:50`, `content_key`) hashes `source | lowercased,
  whitespace-collapsed address`. No borough, no postcode, no coordinates.
- **Scoring** (`hunt/score.py`) substring-matches the neighborhood against your
  own `[areas] tier1/tier2` lists (`area_tier`, :21), plus price headroom and a
  move-in window. Boston neighborhoods in the config, Boston ranking. No LLM.
- **Filtering, per-check caps, the pipeline** (`ingest.py`) — file each listing
  under the first `[[search]]` it fits, cap new rows, store.
- **The whole dashboard** (`web.py`'s JSON API, `static/`) — table, map,
  filters, URL-hash view state, CSV, notes, digest email. It draws whatever
  coordinates it is handed, over generic Leaflet tiles.

## The NYC seams

**Geocoder — `geocode.py`.** `geocode_full()` calls NYC GeoSearch (:8), which
knows only the five boroughs, returning lat/lng plus a BBL (the NYC tax-lot id).
`census_geocode()` (:57) is the keyless US Census fallback added for Jersey City;
its `bbl` is always `""`, since there is no tax lot outside NYC. *Proposed seam:*
`geocode_for(address, city_profile)` — the profile picks the provider chain and
the sanity box. Two callers: `enrich()` (`web.py:526-535`) and `_anchor()` (:167).

**Building facts — `building.py`.** PLUTO by BBL (:13, `lookup` :40) gives
elevator / walk-up / condo, floors, units and year built. No BBL, no lookup —
`web.py:532-533` records that explicitly. *Proposed seam:* an optional per-city
provider. **Absent is a valid answer**: the class helpers already return `None`
for "doesn't say" (:23-37) and the UI shows a blank, not a guess.

**Transit — `metro.py` + `stations.json`.** `nearest()` is haversine over a
vendored 500-station list, zero network, provenance in the file's `source` key.
*Proposed seam:* the profile names its station file, so Boston ships an MBTA
list beside NYC's. `nearest()` doesn't know what a subway is.

**Areas — `geogates.py`.** The biggest seam, and the one to extract first. An
area today is one character: the BBL first digit 1–5 (:9-10), tested against the
geocoded BBL in `outside_geo` (:62-64), plus a per-area keyword regex for the
cheap text pre-screen (`BOROUGH_WORDS`, :12-22) and a hard `ALWAYS_OUT_RE`
blocklist of neighboring towns (:26-29). *Proposed seam:* a `CityProfile`
dataclass holding area names and codes, the word regexes, the always-out list,
the craigslist site and subareas, the station file and the geocode/building
providers; `load_gates()` (:38) resolves names through the active profile rather
than a module-level dict. The code is already not strictly a BBL digit: Jersey
City is `"J"`, which no BBL starts with — JC rows carry no BBL at all, so
`outside_geo` skips the digit test and judges them on text and coordinates.

**Craigslist base URL — `hunt/craigslist.py`.** `BASE` is hardcoded to
`https://newyork.craigslist.org/search` (:15); `AREA_CODE` maps each area to a
subarea path segment (:13-14). *Proposed seam:* both move onto the profile.
`ingest._craigslist_areas()` (:42-59) already derives the set to fetch from the
user's gates, so it needs the mapping, not the city.

Two smaller ones: `sources/rentcast.py:21` defaults to `city="New York",
state="NY"`, and the wizard's checkboxes are a literal list in `static/app.js:462`.

## What Jersey City taught

- **Opt-in areas work.** JC is never on by default (`ALL_BOROUGHS`,
  `configwrite.py:20`, is still the five boroughs), and every mechanism is gated
  on the tick: the census fallback needs `"J" in gates.borough_digits`
  (`web.py:528`), `jsy` needs JC selected. Untick it and you pay nothing.
- **A fallback geocoder plus a sanity box works.** GeoSearch doesn't answer for
  New Jersey, so JC rows fall through to Census — but only if the row's text
  reads as JC, and only if the answer lands inside `JC_BOX` (`web.py:502`,
  `_jc_fallback` :506-519). Without it: some other Newark Ave in America.
- **Honesty about missing data works.** PLUTO stops at the Hudson, so JC rows
  have no BBL and therefore no building class, floors or year built — the app
  leaves them blank and says so, in the README and `docs/customize.md`. A port
  that fakes those fields is worse than one that leaves them empty.

Text screening, though, needs local knowledge. `BOROUGH_WORDS["J"]` guards
`\bjersey\b(?!\s+ave)` because New Jersey Ave is in Brooklyn; `ALWAYS_OUT_RE`
guards `newark(?!\s+av)` because Newark Ave is in Jersey City; and since `jsy`
spans north Jersey, `JC_KEEP_RE` (`hunt/craigslist.py:17-18`) filters it back to
JC landmarks. Every city needs its own hand-written version.

## Suggested PR series

**PR 1 — extract `CityProfile`, NYC as the only profile, zero behavior change.**
Move `BOROUGH_DIGIT`, `BOROUGH_WORDS`, `ALWAYS_OUT_RE`, craigslist `BASE` and
`AREA_CODE`, the station filename and the geocode/building providers into one
frozen dataclass with an `NYC` instance; nothing selects it yet. The existing
181 tests are the acceptance criterion: they must pass untouched.

**PR 2 — the selector.** `[hunt] city = "nyc"`, defaulting to `"nyc"` when the
key is absent, threaded from `config.py` down to the places that already take
`gates`. Still one profile, still no behavior change; the PR proves the wiring
exists and that an unset key is indistinguishable from today. The wizard's
checkboxes come from the profile here, not a list in `app.js`.

**PR 3 — a second profile as proof.** Boston or Chicago: area names and word
regexes, always-out towns, the craigslist site and subareas, a station file, a
geocoder chain with a bounding box, and an honest "no building facts" provider
unless the city has a public PLUTO equivalent. Ship it opt-in, the way JC is —
and if it has to reach back and reshape PR 1's dataclass, the seams were wrong.

Don't skip to PR 3. A second city added without PR 1 becomes a second set of
`if city == ...` branches, which is where this kind of port usually dies.

## Non-goals

- **No LLM.** Scoring stays deterministic (`hunt/score.py`). "Ask a model which
  neighborhood this is" is not a substitute for a geocoder and a word list.
- **No browser automation.** `hunt/http.py` is stdlib `urllib`: one sequential,
  jittered GET at a time. A city whose listings need a headless browser is out
  of scope.
- **Blocked means blocked.** If a site answers 403, the answer is its alert
  emails — the trade this app already made for StreetEasy and Zillow — not
  evasion. That constraint does not get relaxed for a new city.
