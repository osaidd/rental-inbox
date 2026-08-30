"""rental-inbox CLI: init | pull | serve.

Everything lives in ONE folder (default ~/rental-inbox): config.toml, .env,
data/listings.db. No flags needed for normal use — `rental-inbox serve` creates
the folder on first run and the dashboard walks you through setup.
"""
import argparse
import os
import socket
import threading
import webbrowser
import shutil
import sys
import tempfile
from pathlib import Path

from . import __version__
from . import config as config_mod
from . import demo as demo_mod
from . import geogates
from . import ingest as ingest_mod
from .config import load_env as _load_env
from .mail import MailError
from .store import Store

EXAMPLE = Path(__file__).parent / "config.example.toml"
PLUGIN_TEMPLATE = Path(__file__).parent / "plugin_template.py"
DEFAULT_PORT = 8377


def pick_port(want: int, tries: int = 20) -> int:
    """The requested port, or the next free one — a second launch must not
    die on 'address already in use' (the app may already be running)."""
    for port in range(want, want + tries):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    return want


def default_config() -> str:
    """~/rental-inbox/config.toml, overridable via RENTAL_INBOX_HOME (tests, portability)."""
    home = os.environ.get("RENTAL_INBOX_HOME") or str(Path.home() / "rental-inbox")
    return str(Path(home) / "config.toml")


def ensure_config(config_path: str) -> Path:
    """Create the config from the packaged example if it doesn't exist yet,
    and seed the sources/ drop-in plugin folder with a working template."""
    dst = Path(config_path).resolve()
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(EXAMPLE, dst)
        print(f"created {dst}", flush=True)
    sources_dir = dst.parent / "sources"
    sources_dir.mkdir(exist_ok=True)
    template_dst = sources_dir / "_template.py"
    if not template_dst.exists():
        shutil.copy(PLUGIN_TEMPLATE, template_dst)
    return dst


def _paths(config_path: str):
    cfg_file = Path(config_path).resolve()
    return cfg_file, cfg_file.parent / "data" / "listings.db"


def cmd_init(args) -> int:
    dst = Path(args.config)
    if dst.exists():
        print(f"{dst} already exists")
        return 1
    ensure_config(args.config)
    print("Next: run `rental-inbox serve` — the dashboard will walk you through "
          "connecting your Gmail. (Or edit the config by hand if you prefer.)")
    return 0


def cmd_pull(args) -> int:
    """Email alerts (when configured) PLUS built-in craigslist scraping PLUS
    drop-in sources/*.py plugins. NOTE: unlike the dashboard's "Check now",
    this does not run RentCast — RentCast's budgeted daily fetch lives only
    in web.full_check, not here."""
    cfg_file, db = _paths(str(ensure_config(args.config)))
    _load_env(cfg_file.parent)
    cfg, imap = config_mod.load(cfg_file)
    store = Store(db)
    gates = geogates.load_gates(cfg_file)
    mail_rc = 0
    stats = ingest_mod.empty_stats()
    try:
        stats = ingest_mod.pull(cfg, imap, store, gates=gates)
    except MailError as e:
        print(f"error: {e}", file=sys.stderr)
        mail_rc = 2
    enabled = config_mod.load_sources(cfg_file)
    sources_dir = cfg_file.parent / "sources"
    # run_sources isolates each source's failures internally (stderr note,
    # never raises) -- a blocked scraper/plugin never fails the whole pull.
    src_stats, _failed = ingest_mod.run_sources(cfg, store, enabled, gates=gates,
                                                sources_dir=sources_dir)
    stats = ingest_mod.merge_stats(stats, src_stats)
    print(ingest_mod.summary_line(stats))
    return mail_rc


def cmd_serve(args) -> int:
    import uvicorn
    if getattr(args, "demo", False):
        # Isolated, throwaway home: set RENTAL_INBOX_HOME/DEMO *before*
        # default_config() is consulted so this run never touches the real
        # ~/rental-inbox folder or the real inbox. main() may have already
        # resolved args.config against the un-set env — recompute it now.
        home = Path(tempfile.gettempdir()) / "rental-inbox-demo"
        os.environ["RENTAL_INBOX_HOME"] = str(home)
        os.environ["RENTAL_INBOX_DEMO"] = "1"
        args.config = default_config()
    cfg_file, db = _paths(str(ensure_config(args.config)))
    os.environ["RENTAL_INBOX_CONFIG"] = str(cfg_file)
    _load_env(cfg_file.parent)
    if getattr(args, "demo", False):
        store = Store(db)
        demo_mod.seed(store)
        print(f"demo mode — throwaway data at {cfg_file.parent}")
    port = pick_port(args.port)
    if port != args.port:
        print(f"port {args.port} is in use (already running?) — using {port} instead")
    url = f"http://127.0.0.1:{port}"
    print(f"rental-inbox -> {url}   (files: {cfg_file.parent})", flush=True)
    print("press Ctrl+C to stop", flush=True)
    if sys.stdout.isatty() and not getattr(args, "no_browser", False):
        # tty only: never pops browsers from tests, CI, or the Mac app launcher
        threading.Timer(1.2, webbrowser.open, [url]).start()
    uvicorn.run("rental_inbox.web:app", host="127.0.0.1", port=port, log_level="warning")
    return 0


SUBCOMMANDS = ("init", "pull", "serve")
# Flags that can appear before the subcommand, used only to decide where the
# subcommand token is (see _normalize_argv) -- value-taking flags must skip
# the token that follows them so a flag's value is never mistaken for the
# (missing) subcommand name.
_FLAGS_WITH_VALUE = {"--config", "--port", "--home"}


def _normalize_argv(argv: list[str]) -> list[str]:
    """argparse subparsers require the subcommand token first, but the spec
    promises two things this repo's argparse setup doesn't give for free:
    `uvx rental-inbox` / `uvx rental-inbox --demo` with NO subcommand (defaults
    to serve), and flags allowed to precede an explicit subcommand (e.g.
    `rental-inbox --config x pull`). Scan argv for a known subcommand, skipping
    over flags (and a value-taking flag's value) along the way; move it to the
    front if found elsewhere, or prepend `serve` if none is present at all.
    -h/--help seen before any subcommand token is left untouched so argparse
    prints the TOP-LEVEL usage (listing init/pull/serve) instead of prepending
    `serve` and showing only serve's help."""
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok in SUBCOMMANDS:
            return [tok] + argv[:i] + argv[i + 1:]
        if tok in ("-h", "--help", "--version"):
            return argv
        if tok.startswith("-"):
            i += 2 if (tok in _FLAGS_WITH_VALUE and "=" not in tok) else 1
            continue
        break   # first non-flag token, and it isn't a known subcommand
    return ["serve"] + argv


def main(argv=None) -> int:
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        # Windows consoles default to cp1252 — a fancy character in a banner
        # must never kill the server (v1.0.3 died on a U+2192 arrow; caught by
        # the 3-OS install CI on release day).
        sys.stdout.reconfigure(errors="replace")
    p = argparse.ArgumentParser(prog="rental-inbox",
                                description="Your StreetEasy & Zillow alert emails + Craigslist, "
                                            "turned into one ranked, mapped apartment dashboard "
                                            "for NYC + Jersey City")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in SUBCOMMANDS:
        sp = sub.add_parser(name)
        sp.add_argument("--home", default=None, metavar="DIR",
                        help="use DIR for all files instead of ~/rental-inbox "
                             "(handy for a second account / test instance)")
        sp.add_argument("--config", default=None,
                        help="config.toml path (default: ~/rental-inbox/config.toml)")
        if name == "serve":
            sp.add_argument("--port", type=int, default=DEFAULT_PORT)
            sp.add_argument("--no-browser", action="store_true", help="don't auto-open the dashboard")
            sp.add_argument("--demo", action="store_true",
                            help="seed a throwaway instance and serve it (no Gmail/config needed)")
    if argv is None:
        argv = sys.argv[1:]
    argv = _normalize_argv(list(argv))
    args = p.parse_args(argv)
    if getattr(args, "demo", False) and args.config:
        print("warning: --config ignored in --demo mode (throwaway data dir)",
              file=sys.stderr)
    if getattr(args, "home", None):
        os.environ["RENTAL_INBOX_HOME"] = str(Path(args.home).expanduser().resolve())
    if not args.config:
        args.config = default_config()
    return {"init": cmd_init, "pull": cmd_pull, "serve": cmd_serve}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
