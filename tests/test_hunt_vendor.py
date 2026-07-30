def test_vendored_hunt_importable_and_nyc_hunt_gone():
    from rental_inbox.hunt.config import Config, Search  # noqa: F401
    from rental_inbox.hunt.score import matches, priority  # noqa: F401
    from rental_inbox.hunt import craigslist  # noqa: F401
    # the external package must no longer be imported anywhere in src/
    import pathlib
    src = pathlib.Path("src/rental_inbox")
    offenders = [p for p in src.rglob("*.py") if "nyc_hunt" in p.read_text()]
    assert offenders == []
