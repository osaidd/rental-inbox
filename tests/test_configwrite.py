import tomllib

from rental_inbox.configwrite import read_settings, write_config

BASE = {"gmail": "a@gmail.com", "email_to": "", "boroughs": ["manhattan"],
        "bounds": [40.7, -74.02, 40.8, -73.93], "anchor": "395 9th Ave",
        "no_fee_preferred": True, "move_in": "",
        "searches": [{"name": "studio_1br", "max_price": 3600,
                      "beds_min": 0, "beds_max": 1, "baths_min": 1}],
        "new_per_check": 5, "check_every_minutes": 30}


def test_roundtrip(tmp_path):
    p = tmp_path / "config.toml"
    write_config(p, BASE)
    raw = tomllib.loads(p.read_text())
    assert raw["imap"]["user"] == "a@gmail.com"
    assert raw["email"]["to"] == "a@gmail.com"          # falls back to gmail
    assert raw["hunt"]["boroughs"] == ["manhattan"]
    assert [s["name"] for s in raw["search"]] == ["studio_1br"]
    back = read_settings(p)
    assert back["searches"] == BASE["searches"]
    assert back["bounds"] == BASE["bounds"]


def test_write_is_loadable_by_app(tmp_path):
    from rental_inbox import config as config_mod
    p = tmp_path / "config.toml"
    write_config(p, BASE)
    cfg, imap = config_mod.load(p)                       # must not raise
    assert imap.user == "a@gmail.com" and len(cfg.searches) == 1


def test_no_bounds_omits_key(tmp_path):
    p = tmp_path / "config.toml"
    write_config(p, dict(BASE, bounds=None))
    assert "bounds" not in tomllib.loads(p.read_text())["hunt"]


def test_write_includes_every_key_the_app_reads(tmp_path):
    """Every key config.py / geogates.py / web.py actually load from
    config.toml must be present in the generated file, or the app silently
    falls back to defaults for a wizard-configured install."""
    p = tmp_path / "config.toml"
    write_config(p, BASE)
    raw = tomllib.loads(p.read_text())
    assert raw["hunt"]["move_in"] == ""
    assert raw["hunt"]["no_fee_preferred"] is True
    assert raw["hunt"]["anchor"] == "395 9th Ave"
    assert raw["hunt"]["check_every_minutes"] == 30
    assert raw["imap"]["user"] == "a@gmail.com"
    assert [s["name"] for s in raw["search"]] == ["studio_1br"]
    assert "tier1" in raw["areas"] and "tier2" in raw["areas"]
    assert raw["email"]["to"] == "a@gmail.com"
    assert "craigslist" in raw["sources"] and "rentcast" in raw["sources"]
    assert "new_per_check" in raw["sources"]


def test_areas_passthrough_roundtrip(tmp_path):
    """read_settings carries an existing file's [areas] tier1/tier2 through
    as an opaque passthrough; write_config re-emits it unchanged so a
    read-modify-write (e.g. the wizard editing only searches) doesn't wipe
    out neighborhood tiers the user already set."""
    p = tmp_path / "config.toml"
    write_config(p, BASE)
    settings = read_settings(p)
    assert settings["areas"] == {"tier1": [], "tier2": []}
    settings["areas"] = {"tier1": ["Chelsea"], "tier2": ["SoHo"]}
    write_config(p, settings)
    raw = tomllib.loads(p.read_text())
    assert raw["areas"]["tier1"] == ["Chelsea"]
    assert raw["areas"]["tier2"] == ["SoHo"]
    again = read_settings(p)
    assert again["areas"] == {"tier1": ["Chelsea"], "tier2": ["SoHo"]}


def test_legacy_max_lat_passthrough_preserves_gate_behavior(tmp_path):
    """Osaid's legacy config (max_lat, no boroughs) must read back as
    Manhattan-only with the max_lat cutoff preserved verbatim, and writing
    it back out must not change what geogates.load_gates computes — the
    legacy branch in geogates stays in charge, behavior is unchanged."""
    from rental_inbox import geogates

    p = tmp_path / "config.toml"
    p.write_text('[imap]\nuser = "osaid@gmail.com"\n'
                 '[hunt]\nmax_lat = 40.82\n'
                 '[[search]]\nname = "studio"\nmax_price = 3000\n')
    before = geogates.load_gates(p)

    settings = read_settings(p)
    assert settings["boroughs"] == ["manhattan"]
    assert settings["bounds"] is None
    assert settings["max_lat"] == 40.82

    write_config(p, settings)
    raw = tomllib.loads(p.read_text())
    assert raw["hunt"]["max_lat"] == 40.82
    assert "bounds" not in raw["hunt"]
    assert raw["hunt"]["boroughs"] == ["manhattan"]

    after = geogates.load_gates(p)
    assert after == before


def test_escaping_survives_quotes_backslashes_and_emoji(tmp_path):
    """anchor/search-name values containing a double quote, a backslash, AND
    an astral-plane character (emoji) must produce valid TOML that round-
    trips exactly — json.dumps with the default ensure_ascii=True would
    encode the emoji as a lone UTF-16 surrogate-pair \\uXXXX escape, which
    tomllib rejects as not a Unicode scalar value."""
    p = tmp_path / "config.toml"
    tricky = 'C:\\Users\\o "quoted" 🏠 test'
    settings = dict(BASE, anchor=tricky,
                     searches=[{"name": tricky, "max_price": 3600,
                                "beds_min": 0, "beds_max": 1, "baths_min": 1}])
    write_config(p, settings)
    raw = tomllib.loads(p.read_text())
    assert raw["hunt"]["anchor"] == tricky
    assert raw["search"][0]["name"] == tricky
    back = read_settings(p)
    assert back["anchor"] == tricky
    assert back["searches"][0]["name"] == tricky


def test_mailbox_and_since_days_roundtrip(tmp_path):
    """A custom [imap] mailbox (e.g. a Gmail label like 'Apartments') and
    since_days must survive a read_settings -> write_config cycle, not get
    silently reset to the hardcoded 'INBOX' / 30 defaults."""
    p = tmp_path / "config.toml"
    write_config(p, dict(BASE, mailbox="Apartments", since_days=60))
    raw = tomllib.loads(p.read_text())
    assert raw["imap"]["mailbox"] == "Apartments"
    assert raw["imap"]["since_days"] == 60

    settings = read_settings(p)
    assert settings["mailbox"] == "Apartments"
    assert settings["since_days"] == 60

    write_config(p, settings)
    again = tomllib.loads(p.read_text())
    assert again["imap"]["mailbox"] == "Apartments"
    assert again["imap"]["since_days"] == 60


def test_mailbox_and_since_days_default(tmp_path):
    """No mailbox/since_days set anywhere must still default to INBOX/30,
    matching the pre-existing hardcoded behavior."""
    p = tmp_path / "config.toml"
    write_config(p, BASE)
    raw = tomllib.loads(p.read_text())
    assert raw["imap"]["mailbox"] == "INBOX"
    assert raw["imap"]["since_days"] == 30
    settings = read_settings(p)
    assert settings["mailbox"] == "INBOX"
    assert settings["since_days"] == 30


def test_read_settings_defaults_on_bare_public_config(tmp_path):
    """A config with none of the optional [hunt] geo knobs set should read
    back with the public 'all of NYC' default (matching geogates), not
    silently narrow to Manhattan."""
    p = tmp_path / "config.toml"
    p.write_text('[imap]\nuser = "x@gmail.com"\n'
                 '[[search]]\nname = "studio"\nmax_price = 3000\n')
    settings = read_settings(p)
    assert set(settings["boroughs"]) == {"manhattan", "bronx", "brooklyn",
                                          "queens", "staten_island"}
    assert settings["bounds"] is None
    assert "max_lat" not in settings


def test_jersey_city_roundtrip(tmp_path):
    """boroughs round-trips jersey_city verbatim (write_config/read_settings
    do no validation against a borough whitelist), and geogates maps it to
    the "J" BBL-substitute digit alongside Manhattan's "1"."""
    from rental_inbox import geogates
    p = tmp_path / "config.toml"
    write_config(p, {"gmail": "x@gmail.com", "searches": [],
                      "boroughs": ["manhattan", "jersey_city"]})
    assert read_settings(p)["boroughs"] == ["manhattan", "jersey_city"]
    assert geogates.load_gates(p).borough_digits == frozenset({"1", "J"})
