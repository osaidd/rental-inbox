"""Read alert emails from Gmail over IMAP. The app password comes from the
environment only (RENTAL_INBOX_IMAP_PASS) — never from config, never logged."""
import email
import imaplib
import os
from datetime import date, timedelta
from email.message import Message

from .config import Imap

PASS_ENV = "RENTAL_INBOX_IMAP_PASS"

# source name -> From-header domain (fallback search) and a loose keyword
# (primary search, via Gmail's X-GM-RAW). The keyword also matches emails
# FORWARDED to you (From is the forwarder, not streeteasy.com) as long as the
# word appears in the forwarded content — which it reliably does.
SOURCE_FROMS = {"streeteasy": "streeteasy.com", "zillow": "mail.zillow.com"}
SOURCE_KEYWORDS = {"streeteasy": "streeteasy", "zillow": "zillow"}


class MailError(Exception):
    pass


def _html_part(msg: Message) -> str:
    html = ""
    for part in msg.walk():
        if part.get_content_type() == "text/html":
            payload = part.get_payload(decode=True)
            if payload:
                html = payload.decode(part.get_content_charset() or "utf-8", "replace")
    return html


def fetch(imap: Imap, sources=("streeteasy", "zillow"), password=None) -> list[tuple[str, str]]:
    """Return [(source, html), ...] for matching alert emails in the last N days."""
    password = password or os.environ.get(PASS_ENV)
    if not imap.user:
        raise MailError("config [imap].user is empty — set your Gmail address")
    if not password:
        raise MailError(
            f"{PASS_ENV} is not set. Create a Gmail app password "
            "(myaccount.google.com -> Security -> 2-Step Verification -> App passwords), "
            "then put it in your .env as RENTAL_INBOX_IMAP_PASS.")
    since = (date.today() - timedelta(days=imap.since_days)).strftime("%d-%b-%Y")
    try:
        M = imaplib.IMAP4_SSL(imap.host)
        M.login(imap.user, password)
    except imaplib.IMAP4.error as e:
        raise MailError(
            f"Gmail IMAP login failed ({e}). Check the address, that IMAP is enabled "
            "in Gmail settings, and that you used an app password (not your normal one).") from e
    out = []
    try:
        M.select(imap.mailbox, readonly=True)
        for source in sources:
            keyword = SOURCE_KEYWORDS.get(source)
            frm = SOURCE_FROMS.get(source)
            if not (keyword or frm):
                continue
            # Gmail's X-GM-RAW searches subject+body+headers like the Gmail search
            # box, so it also finds alerts someone FORWARDED to you. Not all IMAP
            # servers support it — fall back to a strict From-header match.
            typ, data = (None, None)
            if keyword:
                try:
                    typ, data = M.search(None, "X-GM-RAW", f'"{keyword}"', "SINCE", since)
                except imaplib.IMAP4.error:
                    typ, data = None, None
            if typ != "OK" and frm:
                typ, data = M.search(None, "FROM", f'"{frm}"', "SINCE", since)
            if typ != "OK" or not data or not data[0]:
                continue
            for num in data[0].split():
                t2, d2 = M.fetch(num, "(RFC822)")
                if t2 != "OK" or not d2 or not d2[0]:
                    continue
                html = _html_part(email.message_from_bytes(d2[0][1]))
                if html:
                    out.append((source, html))
    finally:
        try:
            M.logout()
        except Exception:
            pass
    return out
