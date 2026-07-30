# macOS: a double-click app

Optional. If you'd rather not open a terminal to check apartments, macOS can
get a proper `Rental Inbox.app` that starts the server if it isn't running and
opens the dashboard in your browser.

This one needs the repository, not just the installed command — the launcher
runs `uv run rental-inbox serve` inside your clone.

```bash
git clone https://github.com/osaidd/rental-inbox
cd rental-inbox
uv sync
./app/install-macos.sh --dock
```

That writes `~/Applications/Rental Inbox.app` and, with `--dock`, pins it to
the Dock (which restarts the Dock — expect a one-second flicker). Drop the flag
if you'd rather place it yourself.

Double-click it: if nothing is listening on port 8377 the app starts the server
in the background, waits for it, and opens <http://127.0.0.1:8377>. If the
server is already up it just opens the browser. There's no window and no menu
bar icon — the browser tab is the whole UI.

## What it actually is

A minimal `.app` bundle wrapping `app/launcher.sh`:

- `install-macos.sh` stamps your clone's path into the launcher, writes an
  `Info.plist` with `LSUIElement` (no Dock bounce, no window), and marks the
  bundle native-arm64 so LaunchServices doesn't quietly run it under Rosetta.
- The launcher re-execs itself under `arch -arm64` on Apple Silicon if it was
  started translated, so Python loads the venv's native wheels.
- Server output goes to `~/rental-inbox/logs/app-YYYY-MM-DD.log`.

Nothing is signed or notarized, because nothing is distributed — the bundle is
built on your machine from files you can read.

## Stopping and removing it

The server keeps running after you close the browser tab. To stop it:

```bash
pkill -f "rental-inbox serve"
```

To remove the app (this leaves your data alone):

```bash
rm -rf ~/Applications/"Rental Inbox.app"
```

If you pinned it, drag it out of the Dock afterwards.

## Moving the repo

The launcher has your clone's path baked in at install time. If you move or
rename the folder, re-run `./app/install-macos.sh` from the new location.

## Other platforms

There's no equivalent bundle for Linux or Windows. The same effect is a login
item, a systemd user service, or a shortcut running `rental-inbox serve` — the
app is just a local web server, so anything that starts it works.
