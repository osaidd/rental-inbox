from pathlib import Path

from rental_inbox.sources import PARSERS, streeteasy

FIXTURE = (Path(__file__).parent / "fixtures" / "streeteasy_alert.html").read_text()


def test_parses_real_fixture():
    out = streeteasy.parse(FIXTURE)
    assert len(out) == 5
    first = out[0]
    assert first.source == "streeteasy" and first.search_type == ""
    assert first.address == "348 East 66th Street #2A"
    assert first.neighborhood == "Lenox Hill"
    assert first.price == 4000 and first.beds == 2.0 and first.baths == 1.0
    assert "links.streeteasy.com" in first.url


def test_all_five_addresses_and_prices():
    out = streeteasy.parse(FIXTURE)
    addrs = {l.address for l in out}
    assert "115 Essex Street #4C" in addrs and "638 East 14th Street #5" in addrs
    assert all(l.price >= 3000 for l in out)
    assert all(l.neighborhood for l in out)


def test_gmail_prefixed_classes_still_parse():
    # Gmail rewrites classes as m_-<id>ListingCard-...; parser matches the suffix
    prefixed = FIXTURE.replace('class="ListingCard', 'class="m_-99ListingCard')
    assert len(streeteasy.parse(prefixed)) == 5


def test_studio_and_missing_baths():
    block = (
        '<td class="ListingCard-info--area">Rental Unit in Chelsea</td>'
        '<td class="ListingCard-info--address">200 West 20th Street #3F</td>'
        '<td class="ListingCard-info--price">$2,900 base rent</td>'
        '<td> Studio </td>'
    )
    out = streeteasy.parse(block)
    assert len(out) == 1
    assert out[0].beds == 0.0 and out[0].baths is None and out[0].price == 2900


def test_registry():
    assert PARSERS["streeteasy"] is streeteasy.parse


def test_parses_scraped_extras():
    out = streeteasy.parse(FIXTURE)
    first = next(l for l in out if l.address == "348 East 66th Street #2A")
    assert first.broker.startswith("Michael Fine")
    assert first.image_url.startswith("https://photos.zillowstatic.com/")
    assert first.open_house is True
