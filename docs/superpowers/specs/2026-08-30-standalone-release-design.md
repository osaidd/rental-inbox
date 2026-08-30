# rental-inbox standalone release — design

2026-08-30 · approved by Osaid (approach A+B: simulated peer + install CI, then real peer beta)

## Goal

Make the peer install path a verified fact on machines the author doesn't own,
polish the repo to show-ready, document customization, and prepare (not
execute) the public announcement. The app already works for the author's live
NYC hunt; the risk being closed is **"unverified on their screen."**

## Verified starting state (all checked live this session)

- PyPI has v1.0.0–1.0.2; `uvx rental-inbox` from an empty cache pulls and runs.
- `uvx rental-inbox --demo --no-browser` boots; dashboard HTTP 200; demo
  listings served via `/api/listings`.
- 156 tests pass; CI runs them on Python 3.11/3.12; version tags auto-publish
  to PyPI (trusted publishing).
- No-arg CLI correctly defaults to `serve` (`_normalize_argv`).
- Known gaps: no `--version` flag; CLI description says only "StreetEasy alert
  emails" (stale vs multi-source reality); Windows path documented but never
  executed anywhere.

## Scope

**In:** install CI on 3 OSes; fresh-eyes audit + fixes; coverage — Bronx and
Queens verified, **Jersey City support built**; v1.0.x releases; customization
doc; city-agnostic port *design doc* (follow-up, not built); peer-beta script;
publishing plan (delivered outside the repo).

**Out:** renaming (name stays `rental-inbox`); Docker/hosted demo/installer
re-architecture; building the city port; posting anything anywhere on the
author's behalf.

## Workstream 1 — install CI (the centerpiece)

New workflow `.github/workflows/install.yml`:

- **Matrix:** `ubuntu-latest`, `macos-latest`, `windows-latest`.
- **Steps mirror the README literally, against the published PyPI package**
  (never the checkout): install uv exactly as the README instructs (shell
  script on POSIX, PowerShell on Windows), then run
  `uvx rental-inbox --demo --no-browser --port 8501` in the background, poll
  `http://127.0.0.1:8501/` until HTTP 200 (bounded retries), and assert
  `/api/listings` returns at least one listing. Also assert `--help` exits 0
  and, once the flag exists, that `--version` prints the expected version.
- **Triggers:** weekly cron (catches uv/PyPI/dependency drift), manual
  dispatch, and after each publish via `workflow_run` — with a bounded
  wait-until-the-new-version-is-installable retry loop, since PyPI propagation
  races the publish job. On post-publish runs, assert `--version` equals the
  just-released tag.
- **README:** add an "install · 3 OS" badge next to the tests badge.

## Workstream 2 — fresh-eyes audit

Replay a naive peer on a scratch home (`--home` tempdir, fresh `UV_CACHE_DIR`):

- README followed verbatim, top to bottom; every claim verified or corrected.
- First-run wizard in a real browser: Gmail-skip path; wrong-app-password path
  (error copy must say what to do next); boroughs + map rectangle; search
  builder; first check with an empty inbox (banner wording).
- Wizard copy at the Gmail step must surface two facts at the moment of
  failure: app passwords require 2-Step Verification, and some
  university/Workspace accounts don't offer app passwords at all — skip is the
  fallback and Craigslist still works.
- Demo mode UX: DEMO badge, table interactions (nickname, star, archive,
  multi-select, CSV export), map strip and full map.
- Plugins: drop a real test plugin into `sources/`, confirm it's ingested and
  that a deliberately crashing plugin is skipped with the documented stderr
  note; `_template.py` seeded on first run.
- CLI: fix stale tagline; add `--version` (with test); `init`/`pull` output
  reads sensibly.
- Docs pass: `plugins.md`, `mac-app.md` (double-click path exercised),
  `ARCHITECTURE.md`, `CONTRIBUTING.md`, `PRODUCT.md` — accurate or amended.
- Uninstall works exactly as documented.

## Workstream 3 — fix policy and release

Small findings are fixed immediately and shipped as **v1.0.3** (tag → publish
CI → install CI re-verifies the real artifact on 3 OSes). Anything structural
is listed and decided with Osaid before any build — one build at a time.
Gate for "fixed": test or CI evidence, not assertion.

## Workstream 4 — coverage: all five boroughs + Jersey City

**Bronx and Queens are already supported** end to end (BOROUGH_DIGIT and
neighborhood regexes in `geogates.py`, Craigslist `brx`/`que` area codes,
wizard checkboxes). Deliverable: verify with the audit — a Bronx and a Queens
listing each flow through gate → geocode → PLUTO → nearest subway — and add
gate tests if missing.

**Jersey City is currently hard-excluded** — `ALWAYS_OUT_RE` in `geogates.py`
gates out anything matching "jersey" unconditionally. Support means, when JC
is selected in the wizard (a sixth area checkbox, listed after the boroughs):

- Gate: "jersey city" moves from always-out to allowed-when-selected;
  Hoboken/Yonkers/etc. stay out. JC neighborhood terms (journal square, grove
  street, exchange place, paulus hook, newport, the heights,
  bergen-lafayette, mcginley square) recognized for filing/filtering.
- Craigslist: search the NYC site's New Jersey subarea (`jsy`), then filter
  results to JC by neighborhood/address terms — the subarea covers all of
  north Jersey, so the filter is what keeps it Jersey City.
- Geocoding: NYC GeoSearch cannot resolve JC addresses. Fallback to the
  keyless US Census geocoder for non-NYC addresses (same
  cache-once-per-address rule); a listing that still fails geocoding is kept,
  unmapped, never silently dropped.
- Building facts: PLUTO has no NJ data — elevator/walk-up/condo, floors and
  year built stay honestly blank for JC rows.
- Transit: add the PATH stations (a dozen static entries — Journal Square,
  Grove St, Exchange Pl, Newport on the JC side) to the vendored station
  list so nearest-station works in JC.
- Sources, stated honestly in docs: **StreetEasy does not list NJ** — JC rows
  come from Zillow alerts and Craigslist only.

This is deliberately *not* the city-agnostic port: NYC architecture stays;
JC is the first commuter-belt area, and what it teaches feeds the port spec.

## Workstream 5 — customization

- **Now (NYC-first):** one "Make it yours" doc (`docs/customize.md`, linked
  from README) covering: `[[search]]` rows, borough selection, map rectangle,
  drop-in `sources/*.py` plugins, `--home` second instances, RentCast key, and
  whichever scoring/config knobs `config.example.toml` actually exposes —
  audited against the code, not assumed.
- **Follow-up (designed, not built):** a short city-agnostic port spec naming
  the seams — geocoder interface, building-enrichment interface, area model
  replacing boroughs — and what is already city-agnostic (email parsers,
  dedupe, scoring core). Written so a peer could pick it up as a PR series.

## Workstream 6 — publishing plan (outside the repo)

Delivered as a **local doc, never committed** (marketing strategy doesn't
belong in a public OSS repo): 2–3 LinkedIn post drafts on the authentic
angle (built a real tool for my own NYC move; shipped properly — PyPI, CI,
3-OS install proof; deliberately reads its own alert email instead of fighting
anti-scraping), asset choice (GIF/screenshots), link-in-first-comment
strategy, and a comments crib sheet. Osaid posts; nothing is posted for him.

## Workstream 7 — peer beta (gate B)

After everything above is green: a 10-minute screen-share script for 1–2
friends (what they run, what to silently watch for, three questions to ask
after), also delivered outside the repo. Findings become the final fixes
before the public post.

## Verification gates

1. All 156 existing tests stay green; new behavior (e.g. `--version`) gets a test.
2. Install CI green on ubuntu + macos + windows against the published package.
3. Wizard walkthrough evidenced with screenshots during the audit.
4. Every README claim verified or corrected.
5. Coverage gates: Bronx + Queens listings verified end to end; a JC listing
   passes gate → census-fallback geocode → PATH nearest station with building
   facts blank; unit tests cover the gate change, `jsy` URL, and JC filter.
6. Peer beta run before the LinkedIn post goes out.

## Decisions log

- Name stays `rental-inbox` (live on PyPI/GitHub; rebrand rejected).
- Approach A (simulated peer + install CI) then B (real peer beta). C
  (onboarding re-architecture) rejected.
- Customization: NYC-first docs now; city port designed as follow-up only.
- Jersey City is in scope as the first commuter-belt area (2026-08-30
  addition at approval): Zillow + Craigslist only (StreetEasy has no NJ),
  building facts blank, PATH stations added. Hoboken and the rest of NJ stay
  out for now.
- Publishing assets live outside the public repo.
- rental-inbox is a standalone project; no osaid-os framing anywhere.
