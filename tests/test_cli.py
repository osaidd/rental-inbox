import os
import pathlib
import textwrap

import pytest

import rental_inbox.cli as cli

REPO = pathlib.Path(cli.__file__).parents[2]


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """cmd_pull now also runs built-in scrapers (craigslist) via run_sources —
    never hit the real network in this suite."""
    import rental_inbox.hunt.craigslist as craigslist
    monkeypatch.setattr(craigslist, "fetch", lambda cfg, **k: [])


def test_packaged_example_in_sync():
    assert cli.EXAMPLE.read_text() == (REPO / "config.example.toml").read_text()


def test_init_creates_and_refuses_overwrite(tmp_path, capsys):
    cfg = str(tmp_path / "config.toml")
    assert cli.main(["init", "--config", cfg]) == 0
    assert (tmp_path / "config.toml").exists()
    assert cli.main(["init", "--config", cfg]) == 1


def test_pull_errors_cleanly_without_credentials(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("RENTAL_INBOX_IMAP_PASS", raising=False)
    cfg = tmp_path / "config.toml"
    cli.main(["init", "--config", str(cfg)])
    # example has a placeholder user but no password in env -> clean error, exit 2
    rc = cli.main(["pull", "--config", str(cfg)])
    err = capsys.readouterr().err
    assert rc == 2 and "RENTAL_INBOX_IMAP_PASS" in err


def test_env_loader_reads_dotenv(tmp_path, monkeypatch):
    monkeypatch.delenv("RENTAL_INBOX_IMAP_PASS", raising=False)
    (tmp_path / ".env").write_text("# creds\nRENTAL_INBOX_IMAP_PASS=secret123\n")
    cli._load_env(tmp_path)
    import os
    assert os.environ.get("RENTAL_INBOX_IMAP_PASS") == "secret123"
    monkeypatch.delenv("RENTAL_INBOX_IMAP_PASS", raising=False)


def test_default_config_honors_home_env(tmp_path, monkeypatch):
    monkeypatch.setenv("RENTAL_INBOX_HOME", str(tmp_path / "rihome"))
    assert cli.default_config() == str(tmp_path / "rihome" / "config.toml")


def test_serve_and_pull_autocreate_config(tmp_path, monkeypatch):
    monkeypatch.delenv("RENTAL_INBOX_IMAP_PASS", raising=False)
    cfg = tmp_path / "auto" / "config.toml"
    rc = cli.main(["pull", "--config", str(cfg)])   # auto-creates, then fails on creds
    assert cfg.exists() and rc == 2


def test_pull_runs_drop_in_plugin_sources(tmp_path, monkeypatch, capsys):
    """cmd_pull must be equivalent to the dashboard's Check now: built-in
    scrapers and drop-in sources/*.py plugins run even when the email path
    fails (missing IMAP creds keeps its existing exit code 2)."""
    monkeypatch.delenv("RENTAL_INBOX_IMAP_PASS", raising=False)
    cfg = tmp_path / "config.toml"
    cli.main(["init", "--config", str(cfg)])
    sources_dir = tmp_path / "sources"
    (sources_dir / "myplugin.py").write_text(textwrap.dedent("""
        from rental_inbox.models import Listing

        SOURCE = "myplugin"

        def fetch(search):
            return [Listing(url="https://example.com/1", source="myplugin",
                            search_type="", price=3500, address="1 Plugin St",
                            neighborhood="Lenox Hill", beds=2, baths=1)]
    """))
    rc = cli.main(["pull", "--config", str(cfg)])
    captured = capsys.readouterr()
    assert rc == 2 and "RENTAL_INBOX_IMAP_PASS" in captured.err  # mail failure keeps its exit code
    assert "new=1" in captured.out                               # plugin still ran and stored


def test_demo_with_explicit_config_warns_and_is_ignored(tmp_path, monkeypatch, capsys):
    """--demo always uses the throwaway tempdir home; an explicit --config
    passed alongside it is silently overridden, so the CLI must say so."""
    import uvicorn
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: None)
    explicit_cfg = tmp_path / "explicit" / "config.toml"
    try:
        rc = cli.main(["serve", "--demo", "--config", str(explicit_cfg)])
        assert rc == 0
        err = capsys.readouterr().err
        assert "warning: --config ignored in --demo mode" in err
        assert not explicit_cfg.exists()   # demo mode never touched the explicit path
    finally:
        for k in ("RENTAL_INBOX_HOME", "RENTAL_INBOX_DEMO", "RENTAL_INBOX_CONFIG"):
            os.environ.pop(k, None)


def test_ensure_config_seeds_sources_template(tmp_path):
    cfg = str(tmp_path / "config.toml")
    cli.ensure_config(cfg)
    template = tmp_path / "sources" / "_template.py"
    assert template.exists()
    assert template.read_text() == cli.PLUGIN_TEMPLATE.read_text()
    # calling again (config already exists) must not clobber a user's edited template
    template.write_text("# user edited this\ndef fetch(search): return []\n")
    cli.ensure_config(cfg)
    assert "user edited this" in template.read_text()


# --- bare `uvx rental-inbox` / `uvx rental-inbox --demo` (GAP 1) ---
# The spec promises no subcommand needed: bare invocation and flag-only
# invocations must default to `serve`, exactly like typing `serve` explicitly.

def test_bare_main_defaults_to_serve(tmp_path, monkeypatch):
    import uvicorn
    calls = []
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: calls.append((a, k)))
    monkeypatch.setenv("RENTAL_INBOX_HOME", str(tmp_path))
    assert cli.main([]) == 0
    assert len(calls) == 1
    assert (tmp_path / "config.toml").exists()


def test_bare_demo_flag_routes_to_serve_demo(monkeypatch):
    import uvicorn
    calls = []
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: calls.append((a, k)))
    try:
        assert cli.main(["--demo"]) == 0
        assert len(calls) == 1
        assert os.environ.get("RENTAL_INBOX_DEMO") == "1"
    finally:
        for k in ("RENTAL_INBOX_HOME", "RENTAL_INBOX_DEMO", "RENTAL_INBOX_CONFIG"):
            os.environ.pop(k, None)


def test_bare_port_flag_routes_to_serve(tmp_path, monkeypatch):
    import uvicorn
    calls = []
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: calls.append((a, k)))
    monkeypatch.setenv("RENTAL_INBOX_HOME", str(tmp_path))
    assert cli.main(["--port", "9999"]) == 0
    assert calls[0][1]["port"] == 9999


def test_explicit_pull_still_routes_to_pull(tmp_path, monkeypatch):
    monkeypatch.delenv("RENTAL_INBOX_IMAP_PASS", raising=False)
    cfg = tmp_path / "config.toml"
    assert cli.main(["pull", "--config", str(cfg)]) == 2   # missing creds, but reached cmd_pull
    assert cfg.exists()


def test_flag_before_subcommand_still_routes_correctly(tmp_path, monkeypatch):
    """`--config x pull` (flag-then-subcommand) must still reach cmd_pull, not
    get treated as a flag-only/bare invocation that defaults to serve."""
    monkeypatch.delenv("RENTAL_INBOX_IMAP_PASS", raising=False)
    cfg = tmp_path / "config.toml"
    assert cli.main(["--config", str(cfg), "pull"]) == 2
    assert cfg.exists()


def test_bare_help_shows_top_level_usage_not_serve(capsys):
    """`--help` with no subcommand must not get `serve` silently prepended --
    that would show only serve's help instead of the top-level usage line
    listing all three subcommands."""
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "init" in out and "pull" in out and "serve" in out


def test_bare_dash_h_shows_top_level_usage_not_serve(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["-h"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "init" in out and "pull" in out and "serve" in out


def test_pick_port_skips_busy(monkeypatch):
    import socket
    from rental_inbox.cli import pick_port
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    busy = s.getsockname()[1]
    try:
        assert pick_port(busy) != busy      # busy -> next free
        free = pick_port(busy)
        assert free > busy
    finally:
        s.close()
    assert pick_port(busy) == busy          # freed -> honored


def test_home_flag_sets_data_dir(tmp_path, monkeypatch):
    import rental_inbox.cli as cli
    monkeypatch.delenv("RENTAL_INBOX_HOME", raising=False)
    monkeypatch.setattr(cli.uvicorn_run_holder if hasattr(cli, "uvicorn_run_holder") else cli, "cmd_serve", lambda a: 0) if False else None
    seen = {}
    monkeypatch.setattr(cli, "cmd_pull", lambda a: seen.update(cfg=a.config) or 0)
    cli.main(["pull", "--home", str(tmp_path / "elsewhere")])
    assert str(tmp_path / "elsewhere") in seen["cfg"]


def test_version_flag_prints_package_version(capsys):
    import rental_inbox
    with pytest.raises(SystemExit) as e:
        cli.main(["--version"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    assert out.startswith("rental-inbox ")
    assert rental_inbox.__version__ in out
    assert rental_inbox.__version__ != "0.1.0"   # the stale literal this task deletes


def test_help_names_all_sources(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["--help"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    for word in ("StreetEasy", "Zillow", "Craigslist"):
        assert word in out


def test_cli_source_is_cp1252_safe():
    """v1.0.3 died on Windows because a banner contained '→' and Windows
    consoles default to cp1252. Keep every literal in this module encodable."""
    import pathlib
    src = pathlib.Path(cli.__file__).read_text(encoding="utf-8")
    src.encode("cp1252")   # raises UnicodeEncodeError if a stray char returns
