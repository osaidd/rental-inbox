"""Config = the vendored hunt scoring config ([[search]]/[areas]/[hunt]) plus an
[imap] block. Reuses the hunt package's loader/validation so scoring behaves
identically."""
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .hunt import config as nh


@dataclass
class Imap:
    user: str = ""
    host: str = "imap.gmail.com"
    mailbox: str = "INBOX"
    since_days: int = 30
    check_every_minutes: int = 30   # 0 = no automatic checking


def load_env(config_dir: str | Path) -> None:
    """Load KEY=VALUE lines from a .env beside the config into os.environ."""
    envp = Path(config_dir) / ".env"
    if not envp.exists():
        return
    for line in envp.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


def load_anchor(path: str | Path) -> str:
    """The optional [hunt].anchor address ('' when unset)."""
    raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    return str(raw.get("hunt", {}).get("anchor", "") or "").strip()


def load_sources(path: str | Path) -> dict:
    """[sources] toggles for non-email connectors. Craigslist defaults ON
    (keyless, proven); RentCast turns on only when its key is present."""
    raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    src = raw.get("sources", {})
    return {
        "craigslist": bool(src.get("craigslist", True)),
        "rentcast": bool(src.get("rentcast", True)),   # still gated on the key
        # cap on brand-new listings a scraped source may add per check
        # (best-scored first); email alerts are never capped — you asked for those
        "new_per_check": int(src.get("new_per_check", 10)),
    }


def load(path: str | Path) -> tuple[nh.Config, Imap]:
    cfg = nh.load(path)  # raises nh.ConfigError if no [[search]]
    raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    im = raw.get("imap", {})
    hunt = raw.get("hunt", {})
    imap = Imap(
        user=im.get("user", ""),
        host=im.get("host", "imap.gmail.com"),
        mailbox=im.get("mailbox", "INBOX"),
        since_days=int(im.get("since_days", 30)),
        check_every_minutes=int(hunt.get("check_every_minutes",
                                         im.get("check_every_minutes", 30))),
    )
    return cfg, imap
