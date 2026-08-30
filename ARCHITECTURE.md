# Architecture

rental-inbox is a single-user, local-first Python app: one process, one SQLite
file, no daemon, no cloud. This document is the map for someone reading the
code for the first time.

Two directories matter and are easy to confuse:

| Path | What it is |
|---|---|
| `src/rental_inbox/sources/` | **Package code** — the email parsers and built-in connectors that ship with the app. Contributors add here via PR. |
| `~/rental-inbox/sources/` | **Your plugin folder** — drop-in `.py` files on the user's machine, discovered at runtime. Never part of the package. |

Everything the app writes lives in one data home, `~/rental-inbox/`
(override with `RENTAL_INBOX_HOME`, or point at a config with `--config`):

```
~/rental-inbox/
  config.toml          # all user settings; wizard-owned, hand-editable
  .env                 # RENTAL_INBOX_IMAP_PASS (chmod 600), optional API keys
  sources/             # your plugins; _template.py is seeded on first run
  data/listings.db     # SQLite: every listing, note, rating, coordinate
  data/rentcast_last_pull   # one date string — the daily RentCast budget
```

## Module map

| Module | Responsibility |
|---|---|
| `cli.py` | `init` / `pull` / `serve` (+ `--demo`, `--port`, `--config`). Resolves the data home, seeds `config.toml` and `sources/_template.py`. |
| `config.py` | Reads `config.toml` into `(hunt.Config, Imap)`; `[sources]` toggles; `.env` loading; the `[hunt].anchor` address. |
| `configwrite.py` | The inverse: renders the wizard's settings dict to TOML, and parses a `config.toml` back into that dict. Machine-owned file, so no comment preservation. |
| `geogates.py` | Borough + bounding-box gates. Boroughs are BBL first digits (1=MN 2=BX 3=BK 4=QN 5=SI); `bounds = [south, west, north, east]`. Migrates the legacy `max_lat` key. |
| `models.py` | The `Listing` dataclass every source produces. |
| `store.py` | SQLite. Schema, idempotent ALTER-on-open migrations, dedupe key, price tracking, status transitions, the `needs_*` enrichment queues. |
| `ingest.py` | The pipeline: classify → score → cap → store, for email, built-ins and plugins alike. |
| `plugins.py` | Discovers `sources/*.py` in the data home and returns `(name, fetch)` pairs. Skips `_`-prefixed files and anything that fails to import. |
| `mail.py` | Gmail IMAP read. Searches with `X-GM-RAW` (catches forwarded alerts), falls back to a `FROM` header match. Password from the environment only. |
| `email_out.py` | Gmail SMTP send of the saved listings as photo cards. Click-triggered only. |
| `geocode.py` | NYC GeoSearch: address → lat/lng + BBL. Keyless. |
| `building.py` | NYC PLUTO by BBL → building class, floors, units, year built. Keyless. Class-letter helpers for elevator/condo. |
| `metro.py` | Nearest subway station by haversine over the vendored `stations.json`. No network. |
| `demo.py` | 40 deterministic fake listings for `serve --demo`. Idempotent reseed. |
| `web.py` | FastAPI app: JSON API, the check orchestration (`full_check`), enrichment passes, the background check loop. Binds `127.0.0.1`. |
| `sources/streeteasy.py`, `sources/zillow.py` | Alert-email HTML parsers, registered in `sources/__init__.PARSERS`. Fixture-anchored regex. |
| `sources/craigslist_detail.py` | Fetches one Craigslist listing page for the beds/baths/availability the search card omits. |
| `sources/rentcast.py` | RentCast API connector. Off unless `RENTAL_INBOX_RENTCAST_KEY` is set. |
| `hunt/` | Vendored from [nyc-apartment-hunt](https://github.com/osaidd/nyc-apartment-hunt) (MIT): `config.py` (search/areas schema), `score.py` (the priority rules), `craigslist.py` (the search-results scraper), `http.py` (polite stdlib GET). |
| `static/` | The whole frontend: `index.html`, `app.js`, `app.css`, plus a vendored Leaflet. No build step, no framework, no CDN except map tiles and the webfont. |

## The ingest pipeline

Every source, without exception, hands `list[Listing]` to
`ingest.ingest_listings()`:

```
Listing rows
   │
   ├─ geogates.outside_text()   cheap keyword pre-screen (Jersey, unselected
   │                            boroughs) — dropped before anything costs money
   │
   ├─ _resolve_search()         file under the first [[search]] whose
   │                            beds/baths/price it fits; scraped rows trust
   │                            the search that fetched them when beds are
   │                            unknown. No match → dropped.
   │
   ├─ hunt.score.priority()     deterministic high / medium / low
   │
   ├─ new_per_check cap         sort best-first, then store at most N BRAND-NEW
   │                            rows per search-and-side bucket. Known rows are
   │                            never capped — their re-sighting still updates
   │                            price and last_seen.
   │
   └─ store.add()               insert, or record the re-sighting
```

Then, after a full check (`web.full_check`), three passes run over the stored
rows: `enrich_details` (Craigslist listing pages), `enrich` (geocode → BBL →
PLUTO → station), and `enforce_geo` (archive anything whose now-known
coordinates fall outside your gates).

`full_check` is what the dashboard's **Check now** button and the background
loop both call: email (when a password is set) → Craigslist + plugins →
RentCast if its key is present and it hasn't run today. The CLI's
`rental-inbox pull` runs the same pipeline **minus RentCast** — the daily API
budget is spent by the long-running dashboard, not by a cron job that might
fire many times a day. A failing source is caught, named on stderr, and never
stops the others.

## Dedupe

The dedupe key is `sha256(source + "|" + normalized address)`, stored as
`listings.dedupe_key` (`store.content_key`). Address, not URL — StreetEasy's
links are per-send click-tracker tokens (`links.streeteasy.com/u/click?...`),
so URL-keyed dedupe would file the same apartment again on every alert email.
URL is used only as the fallback basis when a source gives no address.

Keying on `(source, address)` and not address alone is deliberate: the same
building from two sources stays two rows, because their prices, photos and
brokers legitimately differ and collapsing them would silently discard one.

A re-sighting is not a no-op. `store.add` bumps `last_seen`, backfills fields
the stored row lacked (photo, broker, labels), and — if the price moved —
copies the old price to `prev_price`, stamps `price_changed_at`, and adopts the
freshly computed priority. The user's own edits (status, nickname, notes) are
never touched.

## Enrichment

Each stage is cached in the row, so an address costs at most two external calls
in its lifetime:

```
address ──GeoSearch──▶ lat, lng, BBL ──PLUTO──▶ bldg_class, floors, units, year
                            │
                            └──stations.json (local)──▶ station, lines, walk_min
```

`bldg_class` is the NYC Department of Finance building class, which is how the
UI knows what a listing didn't say: `D*` or `R4` = elevator, `A/B/C/S*` =
walk-up, `R*` = condo. When the class doesn't say, the UI shows nothing rather
than guessing. Failures mark the row as tried so the app doesn't retry forever.

## The dashboard

FastAPI serving a static, framework-free frontend. Endpoints:

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | The dashboard HTML |
| GET | `/api/listings` | Active + archived rows, counts, config summary, last-check state |
| GET | `/api/map` | Rows with coordinates; geocodes up to 40 pending rows per call |
| GET · POST | `/api/settings` | Read / write the whole wizard settings dict (validates Gmail, app password, searches) |
| POST | `/api/setup` | Legacy shim for the pre-wizard setup card; maps onto `/api/settings` |
| POST | `/api/pull` | Run a full check now (disabled in demo mode) |
| POST | `/api/add` | Ingest a JSON array of listings from an external tool |
| GET | `/api/deleted` | Archived rows |
| POST | `/api/listings/{id}/rate` · `/note` · `/name` · `/restore` | Per-row edits |
| POST | `/api/listings/{id}/{save\|unsave\|dismiss}` | Status changes |
| POST | `/api/email-saved` | Email the starred rows to yourself |

There is no authentication, and that is a deliberate consequence of binding to
`127.0.0.1`: the trust boundary is your machine's loopback interface. Do not
put this behind a public reverse proxy without adding auth first.

The auto-check is an asyncio task started in the app's lifespan; it sleeps
first (so startup and tests never wait on IMAP), skips rather than queues when
a check is already running, and exits immediately in demo mode.

## What this deliberately doesn't do

- **No scraping of sites that block us.** StreetEasy, Zillow and friends answer
  plain HTTP with a Cloudflare 403. There is no headless browser, no proxy
  rotation, no CAPTCHA handling, and no retry campaign against a 403 anywhere
  in this repo. `hunt/http.py` is a stdlib GET with a jittered sleep, and its
  docstring is the policy: *blocked means blocked*. Where a site blocks us, we
  use the email it sends us.
- **No background daemon.** The only scheduler is an in-process asyncio loop
  that lives and dies with the open app. Unattended checking is a cron job
  calling `rental-inbox pull`, by your choice, not ours.
- **No cloud, no account, no telemetry.** Nothing is uploaded. Outbound traffic
  is Gmail, Craigslist, the two NYC open-data endpoints, OpenStreetMap tiles,
  and RentCast if you supply a key.
- **No LLM in the ranking.** Scoring is ~40 lines of rules in `hunt/score.py`,
  so a listing's priority is explainable and reproducible.
- **No multi-user story.** One SQLite file, one credential in one `.env`, no
  auth. Hosting this for other people would need per-user storage, OAuth
  instead of app passwords, sessions, and a real migration story in place of
  ALTER-on-open. All of that is out of scope by design.
