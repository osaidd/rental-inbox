from pathlib import Path

from rental_inbox.sources import PARSERS, zillow

FIXTURE = (Path(__file__).parent / "fixtures" / "zillow_alert.html").read_text()


def test_parses_real_digest():
    out = zillow.parse(FIXTURE)
    assert len(out) == 10
    first = out[0]
    assert first.source == "zillow" and first.price == 5000
    assert first.address == "1399 Park Ave APT 7B"
    assert first.beds == 2.0 and first.baths == 2.0
    assert first.url == "https://www.zillow.com/homedetails/300201171_zpid/"
    assert first.open_house is True and first.broker == "Compass"
    assert first.image_url.startswith("https://photos.zillowstatic.com/")


def test_all_cards_have_core_fields():
    out = zillow.parse(FIXTURE)
    assert all(l.price > 500 and l.address and l.url for l in out)
    assert len({l.url for l in out}) == 10          # zpid-deduped, all distinct
    assert all(l.beds is not None and l.baths is not None for l in out)


def test_registry_and_empty_input():
    assert PARSERS["zillow"] is zillow.parse
    assert zillow.parse("") == []
    assert zillow.parse("<html>no cards</html>") == []


def test_parses_jersey_city_card():
    block = (
        '<table class="mw504 w100p dmBorderGray500"><tr><td>'
        '<h5>$2,600/mo</h5>'
        '<b>1</b>&nbsp;<abbr title="bedrooms">bd</abbr> | '
        '<b>1</b>&nbsp;<abbr title="bathrooms">ba</abbr>'
        '<a href="https://www.zillow.com/homedetails/443322110_zpid/">'
        '<span> 340 Newark Ave APT 2, Jersey City, NJ </span></a>'
        'Listing by: JC Broker'
        '</td></tr></table>')
    out = zillow.parse(block)
    assert len(out) == 1
    assert out[0].address == "340 Newark Ave APT 2"
    assert out[0].neighborhood == "Jersey City"
    assert out[0].price == 2600


def test_nyc_cards_unchanged():
    out = zillow.parse(FIXTURE)
    assert len(out) == 10
    assert all(l.neighborhood == "" for l in out)
