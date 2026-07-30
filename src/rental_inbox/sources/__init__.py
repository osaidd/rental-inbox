from . import streeteasy, zillow

# source name -> parse(html) -> list[Listing]
PARSERS = {"streeteasy": streeteasy.parse, "zillow": zillow.parse}
