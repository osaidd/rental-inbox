#!/bin/zsh
# Rental Inbox.app entry point. Starts the server if it isn't running, then
# opens the dashboard in the browser. REPO_DIR is stamped by install-macos.sh.
# LaunchServices sometimes runs unsigned shell apps under Rosetta; re-exec
# native so Python loads the venv's arm64 wheels.
if [[ "$(uname -m)" != "arm64" && "$(sysctl -n hw.optional.arm64 2>/dev/null)" == "1" ]]; then
  exec arch -arm64 /bin/zsh "$0" "$@"
fi
REPO_DIR="__REPO_DIR__"
PORT=8377
UV="$HOME/.local/bin/uv"; command -v uv >/dev/null 2>&1 && UV="$(command -v uv)"
mkdir -p "$HOME/rental-inbox/logs"
if ! lsof -iTCP:$PORT -sTCP:LISTEN >/dev/null 2>&1; then
  cd "$REPO_DIR" || exit 1
  nohup "$UV" run rental-inbox serve --port $PORT \
    >> "$HOME/rental-inbox/logs/app-$(date +%Y-%m-%d).log" 2>&1 &
  for _ in {1..60}; do
    lsof -iTCP:$PORT -sTCP:LISTEN >/dev/null 2>&1 && break
    sleep 0.25
  done
fi
open "http://127.0.0.1:$PORT"
