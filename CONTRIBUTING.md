# Contributing

Bug reports, parsers for new alert emails, and NYC-adjacent improvements are
all welcome. This is a small codebase on purpose — please keep changes small
too.

## Setup

Needs Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/osaidd/rental-inbox
cd rental-inbox
uv sync                # installs the app plus the dev group (pytest, httpx)
uv run pytest          # 135 tests, about a second
```

To run the app against a scratch data folder instead of your real one:

```bash
RENTAL_INBOX_HOME=/tmp/ri-dev uv run rental-inbox serve
uv run rental-inbox serve --demo        # or just look at seeded fake data
```

## Ground rules

- **Tests are required.** Every PR that changes behaviour ships tests that fail
  without the change. `uv run pytest` must be green.
- **A new email parser must be fixture-anchored.** Save one real alert email's
  HTML to `tests/fixtures/<source>_alert.html`, redact anything personal
  (recipient address, tracking ids in visible text), and assert against it the
  way `tests/test_streeteasy.py` and `tests/test_zillow.py` do. Then register
  the parser in `src/rental_inbox/sources/__init__.py` (`PARSERS`) and add its
  From-domain and keyword to `mail.SOURCE_FROMS` / `mail.SOURCE_KEYWORDS`.
  Parsers without a fixture are not reviewable and won't be merged.
- **Config keys are additive.** Existing installs must keep working after an
  upgrade with no edits: new keys get defaults in `config.py`/`configwrite.py`,
  and DB columns go in `store.MIGRATION_COLUMNS` (ALTER-on-open, idempotent).
  If you touch `config.example.toml`, update **both** copies — the root one and
  `src/rental_inbox/config.example.toml`. A test asserts they're byte-identical.
- **No scraping of sites that block plain HTTP.** No headless browsers, no
  proxy rotation, no CAPTCHA solving, no hammering a 403. If a site blocks us,
  the answer is its alert emails or nothing. See `hunt/http.py`.
- **Stdlib first.** The runtime dependencies are FastAPI and uvicorn. A PR that
  adds a third one needs to argue for it.
- **Local-first stays local.** Nothing new may phone home, and the server keeps
  binding `127.0.0.1`.
- **Keep NYC facts keyless.** Enrichment uses free public endpoints (GeoSearch,
  PLUTO) and vendored data (MTA stations). Anything requiring a paid key must
  be optional and off by default, the way RentCast is.

## Where things go

Read [ARCHITECTURE.md](ARCHITECTURE.md) first — especially the distinction
between the `sources/` **package** (built-in parsers and connectors, changed by
PR) and the user's `~/rental-inbox/sources/` **plugin folder** (local drop-ins,
documented in [docs/plugins.md](docs/plugins.md)). If your idea is a source
only you need, a plugin is the better home for it, and needs no PR at all.

## Pull requests

- One concern per PR, with a description that says what breaks without it.
- Match the surrounding style: short modules, docstrings that explain *why*,
  no comments restating the code.
- Note any user-visible change (a new config key, a new column, a changed
  default) in the PR body so it can be mentioned in the release notes.

By contributing you agree your work is licensed under the MIT License in
[LICENSE](LICENSE).
