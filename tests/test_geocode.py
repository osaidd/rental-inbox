import json

from rental_inbox.geocode import geocode, geocode_full, search_url

GEOJSON = json.dumps({"features": [{"geometry": {"type": "Point",
          "coordinates": [-73.961, 40.764]}}]})


def test_geocode_parses_latlng_and_strips_unit():
    seen = {}
    def fake_get(url): seen["url"] = url; return GEOJSON
    out = geocode("348 East 66th Street #2A", get=fake_get)
    assert out == (40.764, -73.961)                 # (lat, lng) from [lng, lat]
    assert "%232A" not in seen["url"] and "#2A" not in seen["url"]  # unit stripped
    assert "66th+Street" in seen["url"] or "66th%20Street" in seen["url"]


def test_geocode_no_result_returns_none():
    assert geocode("nowhere", get=lambda u: '{"features": []}') is None


def test_geocode_network_error_returns_none():
    def boom(u): raise OSError("offline")
    assert geocode("x", get=boom) is None


def test_geocode_bad_json_returns_none():
    assert geocode("x", get=lambda u: "not json") is None


def test_geocode_full_returns_bbl():
    geojson = json.dumps({"features": [{"geometry": {"coordinates": [-73.961, 40.764]},
        "properties": {"addendum": {"pad": {"bbl": "1014400031"}}}}]})
    out = geocode_full("348 East 66th Street", get=lambda u: geojson)
    assert out == {"lat": 40.764, "lng": -73.961, "bbl": "1014400031", "label": ""}
    # missing addendum -> bbl "" but coords still usable
    plain = json.dumps({"features": [{"geometry": {"coordinates": [-73.9, 40.7]},
        "properties": {}}]})
    assert geocode_full("x", get=lambda u: plain)["bbl"] == ""
