"""Parse Zillow rental alert emails (instant-updates@mail.zillow.com digests).

Anchored on the digest's card structure (verified against a real email):
each listing is a `mw504 w100p dmBorderGray500` table containing an h5 price
("$5,000/mo"), a specs line (<b>2</b> bd | <b>2</b> ba | <b>1,031</b> sqft),
the address line ("1399 Park Ave APT 7B, New York, NY" — Jersey City, NJ works too), "Listing by: X",
an optional open-house row, a photos.zillowstatic.com image, and hrefs whose
zpid gives us a stable canonical URL (homedetails/{zpid}_zpid)."""
import html as htmlmod
import re

from ..models import Listing

CARD_SPLIT = re.compile(r'class="mw504 w100p dmBorderGray500')
ZPID_RE = re.compile(r'(\d{6,})_zpid')
PRICE_RE = re.compile(r'\$([\d,]+)\s*/\s*mo')
BEDS_RE = re.compile(r'<b>([\d.]+)</b>&nbsp;<abbr title="bedrooms"')
BATHS_RE = re.compile(r'<b>([\d.]+)</b>&nbsp;<abbr title="bathrooms"')
ADDR_RE = re.compile(r'>\s*([^<>]{4,90}?,\s*(?:New York,\s*NY|Jersey City,\s*NJ)[^<]{0,10})\s*<')
BROKER_RE = re.compile(r'Listing by:\s*([^<]+)')
IMAGE_RE = re.compile(r'(https://photos\.zillowstatic\.com/[^"\s\\]+)')
STUDIO_RE = re.compile(r'Studio', re.I)


def parse(html: str) -> list[Listing]:
    out, seen = [], set()
    for block in CARD_SPLIT.split(html)[1:]:
        pm = PRICE_RE.search(block)
        am = ADDR_RE.search(block)
        if not pm or not am:
            continue
        zm = ZPID_RE.search(block)
        zpid = zm.group(1) if zm else ""
        if zpid and zpid in seen:
            continue
        seen.add(zpid)
        raw_addr = htmlmod.unescape(am.group(1))
        if ", Jersey City" in raw_addr:
            address, neighborhood = raw_addr.split(", Jersey City")[0].strip(), "Jersey City"
        else:
            address, neighborhood = raw_addr.split(", New York")[0].strip(), ""
        bm, bam = BEDS_RE.search(block), BATHS_RE.search(block)
        beds = float(bm.group(1)) if bm else (0.0 if STUDIO_RE.search(block) else None)
        km = BROKER_RE.search(block)
        im = IMAGE_RE.search(block)
        out.append(Listing(
            url=f"https://www.zillow.com/homedetails/{zpid}_zpid/" if zpid else "",
            source="zillow", search_type="",
            price=int(pm.group(1).replace(",", "")),
            address=address, neighborhood=neighborhood,
            beds=beds, baths=float(bam.group(1)) if bam else None,
            broker=htmlmod.unescape(km.group(1)).strip() if km else "",
            image_url=im.group(1) if im else "",
            open_house='title="open house"' in block))
    return out
