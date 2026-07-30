# rental-inbox — product notes

## Register

product — the design serves the task (triaging apartment listings), familiarity
over flair.

## What it is today (v3)

A single-user, local-first app: StreetEasy saved-search alert emails →
IMAP pull (manual button + background auto-check) → parse/dedupe/score →
dashboard (Listings / Map / Deleted), filters, notes, ratings, executive strip,
photo-rich "Email saved" digest. One folder (`~/rental-inbox/`) holds config,
`.env` (Gmail app password), SQLite DB, and logs.

## Design system (keep consistent when extending)

- Light, system-font UI. Tokens in `static/app.css` `:root` — ink/dim/line/panel
  plus blue (action), green (good/new), amber (starred/medium), red (error).
- Color is meaning: green pin = new this check, amber = starred, blue = older.
- Pills for states (priority badges, filter chips, stat chips); cards for
  listings; no modals anywhere — everything inline.
- Every interactive element: hover + `:focus-visible` states.

## Current single-user assumptions (fine now, blockers if productized)

1. **Credentials**: one Gmail app password in a process-wide env var and a local
   `.env`. Hosted/multi-user needs a per-user encrypted credential store and
   OAuth (gmail.readonly) instead of app passwords.
2. **Storage**: one SQLite file per install. Multi-user needs per-user DBs or a
   tenant column + a real migration story (current ALTER-on-open is fine
   single-user).
3. **Server**: FastAPI on 127.0.0.1, zero auth — safe because localhost-only.
   Any remote deployment needs sessions/auth before anything else.
4. **Mail checking**: in-process asyncio loop, runs only while the app is open.
   A product wants a worker (or Gmail push notifications) that runs unattended.
5. **Third-party quotas**: OSM tile usage policy and NYC GeoSearch are fine for
   personal volumes; a product needs a paid tile provider and a geocoding plan.
6. **Parsers**: fixture-anchored regex per source; email template changes break
   quietly (listings just stop appearing). A product needs parse-failure alerts
   (e.g. "0 cards parsed from an email that matched the search").

## Dependency licenses (all redistribution-safe)

- Leaflet 1.9.4 — BSD-2-Clause (vendored in `static/`).
- OpenStreetMap tiles — attribution required (present on the map).
- NYC GeoSearch — public service, no key.
- FastAPI/uvicorn/pydantic — MIT/BSD.

## Roadmap parking lot

- Zillow alert parser (registry ready; needs one real alert email as fixture).
- macOS notification on new HIGH listings (one-line osascript after auto-check).
- Commute-time overlay on the map (needs a routing API — product-tier decision).
