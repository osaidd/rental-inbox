from datetime import date

from rental_inbox.sources.craigslist_detail import fetch_detail, parse

PAGE = """<div class="attrgroup">
  <span class="attr important">
      1BR / 1Ba
  </span>
  <span class="attr important available-now">available now</span>
</div>"""


def test_parse_beds_baths_available_now():
    out = parse(PAGE, today=date(2026, 7, 9))
    assert out == {"beds": 1.0, "baths": 1.0, "available_date": "2026-07-09"}


def test_parse_dated_availability_and_year_rollover():
    html = '<span class="attr important">2BR / 2Ba</span> available Aug 15'
    assert parse(html, today=date(2026, 7, 9))["available_date"] == "2026-08-15"
    # month already past -> next year
    html2 = '<span class="attr important">2BR / 2Ba</span> available Feb 1'
    assert parse(html2, today=date(2026, 7, 9))["available_date"] == "2027-02-01"


def test_parse_data_date_wins():
    html = 'data-date="2026-09-01" <span class="attr important">0BR / 1Ba</span>'
    out = parse(html)
    assert out["available_date"] == "2026-09-01" and out["beds"] == 0.0


def test_parse_missing_fields():
    out = parse("<html>nothing here</html>")
    assert out == {"beds": None, "baths": None, "available_date": ""}


def test_fetch_detail_never_raises():
    def boom(u): raise OSError("offline")
    assert fetch_detail("http://x", get=boom) is None
    assert fetch_detail("", get=lambda u: PAGE) is None
