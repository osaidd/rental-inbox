# rental-inbox plugin template.
#
# Copy this file to a new name inside your sources/ folder, e.g.
#   ~/rental-inbox/sources/mysite.py
# Any *.py file there (except ones starting with `_`, like this one) is
# auto-discovered on every check -- no config edit needed. If it breaks,
# rental-inbox skips it and prints a note to stderr; it never stops the rest
# of your check.
#
# Required: a `fetch(search)` function returning a list of Listing rows.
# rental-inbox calls it ONCE PER [[search]] block in your config.toml.
#
# Optional: SOURCE = "your-label" sets the name shown in the dashboard's
# source column (defaults to this file's name, e.g. "mysite").

from rental_inbox.models import Listing

SOURCE = "example-site"


def fetch(search):
    """`search` is one rental_inbox.hunt.config.Search from config.toml, with:
        search.name        -- the [[search]] block's name, e.g. "one_two_br"
        search.max_price    -- int
        search.beds_min      -- float
        search.beds_max      -- float
        search.baths_min     -- float

    Return a list of rental_inbox.models.Listing. Fields:
        url             -- required; the link shown in the UI, and the
                            de-duplication key ONLY when address is blank
                            (see address below -- set both if you have them)
        source          -- required (rental-inbox overwrites this with SOURCE
                            above, so any value here is fine)
        search_type     -- required (rental-inbox overwrites this with the
                            search's name, so any value here is fine)
        price           -- required, int
        address         -- str, default "" -- de-duplication is keyed on
                            (source, normalized address) when address is
                            non-empty, so set this whenever you can; url is
                            only the fallback key
        neighborhood    -- str, default ""
        beds            -- float | None, default None
        baths           -- float | None, default None
        no_fee          -- bool, default False
        available_date  -- str, default ""
        posted_date     -- str, default ""
        broker          -- str, default ""
        image_url       -- str, default ""
        open_house      -- bool, default False
        update_label    -- str, default ""

    A real plugin would fetch/scrape search.max_price etc. against your site
    of choice here. This template just returns one fake row so you can see
    it flow through to the dashboard.
    """
    return [
        Listing(  # delete this line (and the fake row below) once you wire up a real fetch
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
