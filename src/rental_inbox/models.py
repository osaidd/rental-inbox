"""Listing shape for rental-inbox. Superset of the vendored hunt package's core
fields (same names, so hunt.score duck-types on it) plus email-scraped extras."""
from dataclasses import dataclass


@dataclass
class Listing:
    url: str
    source: str
    search_type: str
    price: int
    address: str = ""
    neighborhood: str = ""
    beds: float | None = None
    baths: float | None = None
    no_fee: bool = False
    available_date: str = ""
    posted_date: str = ""
    broker: str = ""
    image_url: str = ""
    open_house: bool = False
    update_label: str = ""
