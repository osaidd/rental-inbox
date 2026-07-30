import pathlib
import shutil

import pytest
from rental_inbox.hunt.config import ConfigError

from rental_inbox.config import load

EXAMPLE = pathlib.Path(__file__).parents[1] / "config.example.toml"


def test_load_example(tmp_path):
    p = tmp_path / "config.toml"
    shutil.copy(EXAMPLE, p)
    cfg, imap = load(p)
    assert [s.name for s in cfg.searches] == ["one_two_br", "studio"]
    assert cfg.searches[0].max_price == 5000 and cfg.searches[0].beds_max == 2
    assert "Lenox Hill" in cfg.tier1
    assert imap.user == "you@gmail.com" and imap.host == "imap.gmail.com"
    assert imap.mailbox == "INBOX" and imap.since_days == 30


def test_missing_search_raises(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('[imap]\nuser="x@gmail.com"\n')
    with pytest.raises(ConfigError):
        load(p)
