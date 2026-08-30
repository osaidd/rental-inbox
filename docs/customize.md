# Make it yours

Everything the app does comes out of one file: `~/rental-inbox/config.toml`.
The dashboard's Settings page edits the same file and the app re-reads it on
every request, so a hand-edit lands on the next check — no restart. Settings
rewrites the file from a template, though, so comments don't survive a round
trip.

## Searches

```toml
[[search]]
name = "one_two_br"
max_price = 5000
beds_min = 1
beds_max = 2
baths_min = 1
```

`name` and `max_price` are required; `beds_min` (0), `beds_max` (99) and
`baths_min` (0) fill themselves in, and at least one `[[search]]` must exist or
the config won't load. Each listing is filed under the **first** row it fits,
top to bottom — so put narrow, cheap rows above broad ones — and one that fits
no row is dropped. A row fits on price at or under `max_price`, beds inside
`beds_min`–`beds_max`, and baths at least `baths_min`.

Unknown beds or baths never disqualify anything: alert emails and Craigslist
cards routinely omit them, and dropping those would throw away real
apartments. A scraped row with no beds is trusted to the search that fetched
it once the price clears, and an exact bracket like 2–2 seeds the bed count.

## Areas

```toml
[hunt]
boroughs = ["manhattan", "brooklyn", "jersey_city"]
bounds = [40.70, -74.02, 40.80, -73.93]   # [south, west, north, east]
```

`boroughs` takes any of `manhattan`, `bronx`, `brooklyn`, `queens`,
`staten_island`, `jersey_city`. Leave the key out and you get the five NYC
boroughs — **Jersey City is opt-in, never on by default**. `bounds` is the
wizard's optional "Draw a box" rectangle and needs all four numbers. A listing
has to clear both gates: inside a selected area *and* inside the box.

Everything outside is **auto-archived**, not deleted — flip the filter to "All
incl. archived" to see it and restore what the gate got wrong. The gate re-runs
on every map load, so widening your areas later won't un-archive old rows.

Some towns are out regardless of what you tick — Hoboken, Bayonne, Weehawken,
Union City, Secaucus, Newark, Yonkers, Long Island (LIC excepted) — with
street-name guards, since Newark Ave is a Jersey City street and New Jersey
Ave is in Brooklyn.

## Scoring

```toml
[areas]
tier1 = ["Chelsea", "West Village"]
tier2 = ["East Village", "Upper West Side"]
```

Tier matching is a case-insensitive substring test in both directions, so
`"Chelsea"` catches both "Chelsea" and "West Chelsea"; a blank neighborhood is
neither tier. Two conditions decide the rest:

- **headroom** — the listing is no-fee (and `no_fee_preferred` is on), *or*
  it's priced at least $200 under its search's `max_price`.
- **window** — available within ±21 days of `[hunt] move_in`. A missing or
  unparseable date always passes, and most alert emails carry no date at all.

Tier 1 with both is HIGH, tier 1 with either one is MEDIUM, tier 2 inside the
window is MEDIUM, everything else is LOW.

Two things the UI doesn't say. Tier 2 never consults headroom, so a tier-2
listing rides on the date alone — and since unknown dates pass, that means
MEDIUM in practice. And `no_fee_preferred` (on by default) is wired directly
into headroom: with it on, a no-fee listing clears headroom on the no-fee flag
alone, no price cushion needed; with it off, only the $200 price cushion
counts, so a no-fee listing at full price gets no credit for being no-fee.

## Sources

```toml
[sources]
craigslist = true
rentcast = true
new_per_check = 10
```

Both default on. RentCast additionally needs `RENTAL_INBOX_RENTCAST_KEY` in
`~/rental-inbox/.env` (free key, 50 calls a month), runs only from the
dashboard's check, and is budgeted to once a day — `rental-inbox pull` never
touches it.

`new_per_check` caps how many **brand-new** listings each `[[search]]` may add
per check, best-scored first — capped per search *and* per side of the Hudson
(NYC / Jersey City), not as one running total. Known listings are never capped,
0 means unlimited, and the cap covers scraped sources and plugins only; alert
emails are never capped, since you asked for those.

Jersey City in particular: StreetEasy doesn't list New Jersey, so JC rows come
from Zillow alerts and Craigslist (the NYC site's north-Jersey subarea,
filtered down to JC). NYC GeoSearch doesn't know JC either, so those addresses
fall back to the keyless US Census geocoder — only with JC ticked, only for
rows whose text reads as JC, only if the answer lands in a JC sanity box. No
NYC tax lot means no PLUTO, so elevator/walk-up, floors and year built stay
blank. Nearest transit works: the vendored station list carries the four
JC-side PATH stops.

## Plugins

Any `.py` in `~/rental-inbox/sources/` defining `fetch(search)` runs on every
check — presence in the folder is the toggle, and files starting with `_` are
skipped. Plugin rows get the same searches, gates, caps and scoring as the
built-ins, and one that crashes is skipped, not fatal. Full guide:
[docs/plugins.md](plugins.md).

## Second instances

```bash
rental-inbox --home ~/rental-inbox-test
```

Its own config, database, `.env` and plugin folder, touching nothing of your
main one. Works on `init`, `pull` and `serve`; `RENTAL_INBOX_HOME` does the
same from the environment, `--config` points at one file directly, and a busy
port rolls to the next free one so both can run at once.

## Cadence

```toml
[hunt]
check_every_minutes = 30   # 0 = off
```

That's the open dashboard re-checking itself; nothing runs while the app is
closed. For that, cron it: `*/30 * * * * ~/.local/bin/rental-inbox pull`.
`pull` does alert emails, Craigslist and your plugins, then prints a one-line
summary. It does not run RentCast.
