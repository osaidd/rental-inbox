"""Drop-in plugin sources: any *.py file dropped into the user's sources/
folder (e.g. ~/rental-inbox/sources/) is auto-discovered and run through the
same ingest pipeline as the built-in connectors. Presence in the folder IS
the toggle -- no config entry needed.

Plugin contract: a module defines `fetch(search) -> list[rental_inbox.models.Listing]`
(called once per configured [[search]]) and, optionally, `SOURCE = "name"` for
the source label (defaults to the filename). Files starting with `_` are
skipped (e.g. the shipped _template.py example).

A broken plugin (import error, no `fetch`, non-callable `fetch`) is skipped
with a stderr note -- it must never stop discovery or the check."""
import importlib.util
import sys
from pathlib import Path


def discover(sources_dir) -> list[tuple[str, callable]]:
    sources_dir = Path(sources_dir)
    if not sources_dir.is_dir():
        return []
    found = []
    for path in sorted(sources_dir.glob("*.py")):
        if path.stem.startswith("_"):
            continue
        try:
            spec = importlib.util.spec_from_file_location(
                f"rental_inbox_plugin_{path.stem}", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        except Exception as e:  # noqa: BLE001 — a broken plugin file must not kill discovery
            print(f"plugin {path.name} failed to load: {e}", file=sys.stderr)
            continue
        fetch = getattr(mod, "fetch", None)
        if not callable(fetch):
            continue
        name = getattr(mod, "SOURCE", path.stem)
        found.append((name, fetch))
    return found
