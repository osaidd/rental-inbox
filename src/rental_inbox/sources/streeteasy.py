"""Parse StreetEasy saved-search alert emails into Listings.

Anchored on StreetEasy's stable ListingCard CSS classes. Gmail rewrites those
classes with an 'm_-<id>' prefix when an email is forwarded or viewed in Gmail;
a raw IMAP-fetched email has them bare. The regexes match the class *suffix* so
both forms parse. Listing links are opaque click-tracker redirects, so the
canonical URL is not recoverable offline — dedupe keys off the address instead.
"""
import html as htmlmod
import re

from ..models import Listing

ADDR_RE = re.compile(r'class="[^"]*ListingCard-info--address"[^>]*>(.*?)</td>', re.S)
AREA_RE = re.compile(r'class="[^"]*ListingCard-info--area"[^>]*>(.*?)</td>', re.S)
PRICE_RE = re.compile(r'\$[\d,]+')
BEDS_RE = re.compile(r'(\d+)\s*Beds?|\bStudio\b', re.I)
BATHS_RE = re.compile(r'([\d.]+)\s*Baths?', re.I)
LINK_RE = re.compile(r'https://links\.streeteasy\.com/[ua]/click[^"\'\s<>]+')
BROKER_RE = re.compile(r'ListingCard-listingBy[^>]*>(.*?)</', re.S)
IMAGE_RE = re.compile(r'https://photos\.zillowstatic\.com/[^"\s\\]+')
PILL_RE = re.compile(r'Pill[^>]*>\s*<span[^>]*>([^<]+)</span>', re.S)


def _text(s: str) -> str:
    return re.sub(r'\s+', ' ', htmlmod.unescape(re.sub(r'<[^>]+>', ' ', s))).strip()


def parse(html: str) -> list[Listing]:
    areas = list(AREA_RE.finditer(html))
    addrs = list(ADDR_RE.finditer(html))
    out = []
    for i, am in enumerate(addrs):
        start = am.start()
        end = addrs[i + 1].start() if i + 1 < len(addrs) else len(html)
        block = html[start:end]
        text = _text(block)
        address = _text(am.group(1))
        if not address:
            continue
        # neighborhood = nearest "Rental Unit in {area}" cell before this address
        prev_areas = [a for a in areas if a.start() < start]
        area = _text(prev_areas[-1].group(1)) if prev_areas else ""
        neighborhood = re.sub(r'^Rental Unit in\s*', '', area, flags=re.I).strip()
        pm = PRICE_RE.search(text)
        if not pm:
            continue
        price = int(pm.group(0).replace('$', '').replace(',', ''))
        bm = BEDS_RE.search(text)
        beds = None
        if bm:
            beds = 0.0 if bm.group(0).strip().lower() == 'studio' else float(bm.group(1))
        bam = BATHS_RE.search(text)
        baths = float(bam.group(1)) if bam else None
        lm = LINK_RE.search(block)
        url = htmlmod.unescape(lm.group(0)) if lm else ""
        bm2 = BROKER_RE.search(block)
        broker = _text(bm2.group(1)).split(" (")[0] if bm2 else ""
        im = IMAGE_RE.search(block)
        image_url = im.group(0) if im else ""
        pill = PILL_RE.search(block)
        update_label = _text(pill.group(1)) if pill else ""
        open_house = "open house" in text.lower()
        out.append(Listing(
            url=url, source="streeteasy", search_type="", price=price,
            address=address, neighborhood=neighborhood, beds=beds, baths=baths,
            broker=broker, image_url=image_url, open_house=open_house,
            update_label=update_label))
    return out
