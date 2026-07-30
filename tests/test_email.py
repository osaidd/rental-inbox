import pytest

from rental_inbox.config import Imap
from rental_inbox.email_out import EmailError, render, send_saved

ROWS = [{"url": "https://links.streeteasy.com/u/click?_e=X", "price": 4000,
         "address": "348 East 66th Street #2A", "neighborhood": "Lenox Hill",
         "beds": 2.0, "baths": 1.0}]


def test_render_lists_saved():
    html = render(ROWS)
    assert "Saved apartments (1)" in html and "348 East 66th Street #2A" in html
    assert "$4,000" in html and "Lenox Hill" in html


def test_render_empty():
    assert "No saved" in render([])


def test_send_requires_recipient(monkeypatch):
    monkeypatch.setenv("RENTAL_INBOX_IMAP_PASS", "pw")
    with pytest.raises(EmailError, match="recipient"):
        send_saved(Imap(user="me@gmail.com"), "", ROWS)


def test_send_requires_rows(monkeypatch):
    monkeypatch.setenv("RENTAL_INBOX_IMAP_PASS", "pw")
    with pytest.raises(EmailError, match="star some"):
        send_saved(Imap(user="me@gmail.com"), "to@gmail.com", [])


def test_send_requires_credentials(monkeypatch):
    monkeypatch.delenv("RENTAL_INBOX_IMAP_PASS", raising=False)
    with pytest.raises(EmailError, match="RENTAL_INBOX_IMAP_PASS"):
        send_saved(Imap(user="me@gmail.com"), "to@gmail.com", ROWS)


def test_render_includes_photo_and_note_when_present():
    rows = [dict(ROWS[0], image_url="https://photos.zillowstatic.com/x.png",
                 notes="great light", broker="Quest Realty")]
    html = render(rows)
    assert '<img src="https://photos.zillowstatic.com/x.png"' in html
    assert "great light" in html and "Quest Realty" in html


def test_render_degrades_without_photo():
    html = render(ROWS)          # ROWS has no image_url
    assert "<img" not in html and "348 East 66th Street #2A" in html
