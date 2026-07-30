import json

from rental_inbox.sources import rentcast

PAYLOAD = json.dumps([
    {"formattedAddress": "77 Clinton St, Apt 5R, New York, NY 10002",
     "price": 3300, "bedrooms": 1, "bathrooms": 1, "city": "New York",
     "listedDate": "2026-07-01T00:00:00Z"},
    {"formattedAddress": "No price here", "bedrooms": 2},          # skipped
    "garbage",                                                      # skipped
])


def test_parse_maps_rows_tolerantly():
    out = rentcast.parse(PAYLOAD)
    assert len(out) == 1
    l = out[0]
    assert l.source == "rentcast" and l.price == 3300
    assert l.address == "77 Clinton St" and l.beds == 1.0
    assert l.posted_date == "2026-07-01"


def test_parse_handles_error_envelope_and_bad_json():
    assert rentcast.parse('{"error": "unauthorized"}') == []
    assert rentcast.parse("not json") == []


def test_fetch_sends_key(monkeypatch):
    seen = {}
    def fake_get(url, key): seen["url"], seen["key"] = url, key; return PAYLOAD
    out = rentcast.fetch(None, "k123", get=fake_get)
    assert seen["key"] == "k123" and "city=New+York" in seen["url"]
    assert len(out) == 1
