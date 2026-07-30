import imaplib

import pytest

from rental_inbox.config import Imap
from rental_inbox.mail import MailError, fetch

RAW_EMAIL = (b"From: noreply@streeteasy.com\r\nSubject: 5 Results\r\n"
             b"Content-Type: text/html\r\n\r\n<html>hi</html>")


class FakeIMAP:
    """Stub of imaplib.IMAP4_SSL. `searches` records every SEARCH call so tests
    can assert which criteria were actually sent to the server."""
    def __init__(self, host):
        self.host = host
        self.searches = []
        self.raw_supported = True

    def login(self, user, password):
        if password != "goodpass":
            raise imaplib.IMAP4.error("AUTHENTICATIONFAILED")

    def select(self, mailbox, readonly=True):
        pass

    def search(self, charset, *criteria):
        self.searches.append(criteria)
        if criteria[0] == "X-GM-RAW" and not self.raw_supported:
            raise imaplib.IMAP4.error("command not supported")
        if criteria[0] == "X-GM-RAW":
            return "OK", [b"1"]
        if criteria[0] == "FROM":
            return "OK", [b"1"]
        return "OK", [b""]

    def fetch(self, num, spec):
        return "OK", [(b"1 (RFC822 {n}}", RAW_EMAIL)]

    def logout(self):
        pass


@pytest.fixture
def fake_imap(monkeypatch):
    holder = {}

    def _ctor(host):
        m = FakeIMAP(host)
        holder["instance"] = m
        return m

    monkeypatch.setattr("rental_inbox.mail.imaplib.IMAP4_SSL", _ctor)
    return holder


def test_fetch_uses_gm_raw_first(fake_imap):
    out = fetch(Imap(user="me@gmail.com"), sources=("streeteasy",), password="goodpass")
    assert len(out) == 1 and out[0][0] == "streeteasy" and "<html>" in out[0][1]
    assert fake_imap["instance"].searches[0][0] == "X-GM-RAW"


def test_fetch_falls_back_to_from_when_gm_raw_unsupported(fake_imap):
    fake_imap_ready = fake_imap
    orig_ctor = fake_imap_ready
    # patch the constructor to produce an instance with raw_supported=False
    import rental_inbox.mail as mail_mod

    def _ctor(host):
        m = FakeIMAP(host)
        m.raw_supported = False
        fake_imap["instance"] = m
        return m
    mail_mod.imaplib.IMAP4_SSL = _ctor
    out = fetch(Imap(user="me@gmail.com"), sources=("streeteasy",), password="goodpass")
    kinds = [c[0] for c in fake_imap["instance"].searches]
    assert "X-GM-RAW" in kinds and "FROM" in kinds
    assert len(out) == 1


def test_wrong_password_raises_clean_mailerror_without_leaking_it(fake_imap):
    with pytest.raises(MailError) as exc:
        fetch(Imap(user="me@gmail.com"), password="wrongpass")
    assert "wrongpass" not in str(exc.value)
    assert "app password" in str(exc.value).lower()


def test_missing_password_raises_before_connecting(fake_imap, monkeypatch):
    monkeypatch.delenv("RENTAL_INBOX_IMAP_PASS", raising=False)
    with pytest.raises(MailError, match="RENTAL_INBOX_IMAP_PASS"):
        fetch(Imap(user="me@gmail.com"), password=None)
    assert "instance" not in fake_imap   # never even opened a connection


def test_missing_user_raises(fake_imap):
    with pytest.raises(MailError, match="imap.*user"):
        fetch(Imap(user=""), password="goodpass")
