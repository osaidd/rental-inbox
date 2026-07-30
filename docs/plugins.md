# Writing a source plugin

rental-inbox ships with a handful of sources. If the place you actually find
apartments isn't one of them, you can add it yourself in one file, without
forking anything.

A plugin is a `.py` file in your data home's plugin folder —
`~/rental-inbox/sources/` — that defines one function, `fetch(search)`. The
app discovers it on the next check. Presence in the folder *is* the toggle;
there is no config entry to add.

> This is the user plugin folder, not the `sources/` package inside the
> installed code. Contributions to the built-in parsers go there, via PR — see
> [CONTRIBUTING.md](../CONTRIBUTING.md).

## The template

`~/rental-inbox/sources/_template.py` is written for you the first time
rental-inbox creates its data home. Files whose name starts with `_` are
skipped by the loader, so the template never runs — copy it to a real name to
start:

```bash
cp ~/rental-inbox/sources/_template.py ~/rental-inbox/sources/mysite.py
```

```python
from rental_inbox.models import Listing

SOURCE = "example-site"


def fetch(search):
    """`search` is one rental_inbox.hunt.config.Search from config.toml, with:
        search.name        -- the [[search]] block's name, e.g. "one_two_br"
        search.max_price   -- int
        search.beds_min    -- float
        search.beds_max    -- float
        search.baths_min   -- float
    """
    return [
        Listing(
            url="https://example.com/listing/123",
            source=SOURCE,
            search_type=search.name,
            price=min(search.max_price, 3000),
            address="123 Example St",
            neighborhood="Example Heights",
            beds=search.beds_min,
            baths=search.baths_min,
        ),
    ]
```

Save it, hit **Check now** in the dashboard (or run `rental-inbox pull`), and
the row shows up with `example-site` in the Source column.

## The contract

| Rule | Detail |
|---|---|
| File location | `~/rental-inbox/sources/*.py` (or `<your data home>/sources/`). Subfolders are not scanned. |
| Entry point | A module-level `fetch(search)` returning `list[Listing]` — or an empty list. A module without a callable `fetch` is ignored silently. |
| Called | Once **per `[[search]]` block** in your `config.toml`. Two searches means two calls per check. |
| Source label | Optional module-level `SOURCE = "name"`. Defaults to the filename without `.py`. This is what appears in the dashboard's Source column. |
| Ignored files | Anything starting with `_`. |
| Failure | An import error, a missing `fetch`, or an exception inside `fetch` is caught: the plugin is skipped, a line goes to stderr, and the rest of the check proceeds. |
| Dependencies | Whatever your interpreter can import. The app itself uses only the stdlib for HTTP (`urllib.request`); you're free to do the same or not. |

Two fields you set are overwritten on the way in: `source` (replaced with your
`SOURCE`) and `search_type` (replaced with the name of the search being
fetched). Set them to anything; they're normalized.

## `Listing` fields

`from rental_inbox.models import Listing`

| Field | Type | Default | Notes |
|---|---|---|---|
| `url` | `str` | required | The link the dashboard opens. Also the dedupe basis **only when `address` is empty**. |
| `source` | `str` | required | Overwritten with `SOURCE`. |
| `search_type` | `str` | required | Overwritten with the current search's name. |
| `price` | `int` | required | Monthly rent, as an int. Compared against each search's `max_price`. |
| `address` | `str` | `""` | The dedupe key when present — set it whenever you can. |
| `neighborhood` | `str` | `""` | Matched against `[areas] tier1/tier2` for scoring, and against the borough keyword pre-screen. |
| `beds` | `float \| None` | `None` | `0` means studio. `None` means unknown, which is treated differently from 0 — see below. |
| `baths` | `float \| None` | `None` | |
| `no_fee` | `bool` | `False` | Feeds the priority rules. |
| `available_date` | `str` | `""` | ISO `YYYY-MM-DD`. Compared against `[hunt] move_in` (±21 days). |
| `posted_date` | `str` | `""` | Informational. |
| `broker` | `str` | `""` | Shown in the email digest, searchable in the table. |
| `image_url` | `str` | `""` | Shown in map popups and the email digest. |
| `open_house` | `bool` | `False` | |
| `update_label` | `str` | `""` | Free-text badge, e.g. what the source called this listing's status. |

## What happens to your rows

Plugin output goes through exactly the same pipeline as the built-in
connectors — nothing about it is a special case:

1. **Geography pre-screen.** Addresses and neighborhoods mentioning boroughs
   you didn't select (or New Jersey, Yonkers, Long Island…) are dropped before
   they're stored. Later, once a row has been geocoded, its BBL borough digit
   and the optional drawn box are enforced again, and anything outside is
   auto-archived (restorable under *All incl. archived*).
2. **Search matching.** Each row is filed under the first `[[search]]` whose
   beds/baths/price it satisfies. A row matching none is dropped. If `beds` is
   `None`, the search that fetched the row is trusted instead (after a price
   check), and when that search has an exact bedroom bracket, e.g. 2–2, `beds`
   is filled in from it. That's why returning `beds=None` is better than
   guessing.
3. **Scoring.** `hunt/score.py` assigns high / medium / low from neighborhood
   tier, `no_fee` or ≥$200 of headroom under the search's `max_price`, and
   whether `available_date` is within 21 days of your move-in.
4. **Per-check cap.** `[sources] new_per_check` (default 10) limits how many
   *brand-new* rows any scraped source may add per check, per search bucket,
   best-scored first. Return 500 rows and 10 land; the rest get another shot
   next check. Already-known rows are never capped — their re-sighting still
   updates price and freshness. Set `new_per_check = 0` for no limit.
5. **Dedupe and price tracking.** The key is `(source, normalized address)`, or
   `(source, url)` if you left the address empty. A second sighting at a
   different price records the old one and shows a ↓/↑ badge.

## Debugging

Run a check in a terminal so you can see what your plugin is saying:

```bash
uv run rental-inbox pull          # or: rental-inbox pull, if installed as a tool
```

The command runs email + Craigslist + your plugins and prints a summary line:

```
found=42 new=7 dup=33 high=2 med=3 low=2 skipped=2
```

- `found` counts every row handed to the pipeline, yours included.
- `skipped` is rows dropped by the geography pre-screen, by matching no
  `[[search]]`, or by the per-check cap.
- Plugin problems appear on **stderr**, not in that line:
  - `plugin mysite.py failed to load: ...` — the module didn't import.
  - `source mysite failed: ...` — `fetch` raised.
- A plugin with no callable `fetch` is skipped with no message at all. If your
  file seems to do nothing, check the function name first.

Nothing showing up while `found` is climbing usually means step 2 above: your
rows don't fit any `[[search]]`, most often on price or beds.

## Trust

Plugins are ordinary Python, executed in the app's process, with your
permissions. rental-inbox imports every `.py` in that folder without sandbox or
review. That's the same trust model as any package you `pip install` — the
difference is that this folder makes it very easy. Only put code there that you
wrote or read.
