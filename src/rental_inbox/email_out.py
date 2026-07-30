"""Email the starred/saved listings to yourself over Gmail SMTP.

Reuses the same Gmail app password as IMAP (RENTAL_INBOX_IMAP_PASS) — Gmail app
passwords work for both. Sends only when you click "email saved"; nothing is sent
automatically."""
import os
import smtplib
from email.mime.text import MIMEText
from html import escape

from .config import Imap

PASS_ENV = "RENTAL_INBOX_IMAP_PASS"


class EmailError(Exception):
    pass


def _row_html(r: dict) -> str:
    price = f"${r['price']:,}"
    if r.get("prev_price") and r["prev_price"] > r["price"]:
        price += f' <span style="color:#1a7f37">↓ was ${r["prev_price"]:,}</span>'
    bits = [price, r.get("neighborhood") or "?"]
    if r.get("beds") is not None:
        bits.append("Studio" if r["beds"] == 0 else f"{r['beds']:g} bd")
    if r.get("baths") is not None:
        bits.append(f"{r['baths']:g} ba")
    if r.get("broker"):
        bits.append(r["broker"])
    label = r.get("nickname") or r.get("address") or r.get("url") or "listing"
    link = escape(r["url"]) if r.get("url") else ""
    title = f'<a href="{link}" style="color:#0b62c4">{escape(label)}</a>' if link else escape(label)
    photo = (f'<img src="{escape(r["image_url"])}" alt="" width="480" '
             f'style="max-width:100%;border-radius:8px;display:block;margin:0 0 8px">'
             if r.get("image_url") else "")
    note = (f'<div style="color:#333;background:#f6f8f9;border-radius:6px;'
            f'padding:6px 10px;margin-top:6px">📝 {escape(r["notes"])}</div>'
            if r.get("notes") else "")
    return (f'<div style="margin:0 0 22px;font-family:-apple-system,Segoe UI,sans-serif">'
            f'{photo}<b style="font-size:16px">{title}</b><br>'
            f'<span style="color:#555">{escape(" · ".join(bits))}</span>{note}</div>')


def render(rows: list[dict]) -> str:
    if not rows:
        return "<p>No saved listings.</p>"
    items = "".join(_row_html(r) for r in rows)
    return (f'<div style="font-family:-apple-system,Segoe UI,sans-serif;max-width:520px">'
            f'<h2 style="font-weight:650">Saved apartments ({len(rows)})</h2>{items}</div>')


def send_saved(imap: Imap, to: str, rows: list[dict], password=None) -> int:
    """Send the saved rows to `to`. Returns the count sent. Raises EmailError."""
    password = password or os.environ.get(PASS_ENV)
    if not to:
        raise EmailError("no recipient set — add [email].to (your email) to config.toml")
    if not rows:
        raise EmailError("nothing to send — star some listings first")
    if not (imap.user and password):
        raise EmailError(f"Gmail user or {PASS_ENV} not set")
    msg = MIMEText(render(rows), "html")
    msg["Subject"] = f"Saved apartments ({len(rows)})"
    msg["From"] = imap.user
    msg["To"] = to
    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=30) as s:
            s.starttls()
            s.login(imap.user, password)
            s.send_message(msg)
    except (smtplib.SMTPException, OSError) as e:
        raise EmailError(f"SMTP send failed: {e}") from e
    return len(rows)
