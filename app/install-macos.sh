#!/bin/zsh
# Build "Rental Inbox.app" in ~/Applications — double-click to open the dashboard.
# Usage: ./app/install-macos.sh [--dock]     (--dock also pins it to the Dock)
set -e
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
APP="$HOME/Applications/Rental Inbox.app"

mkdir -p "$APP/Contents/MacOS"
sed "s|__REPO_DIR__|$REPO_DIR|" "$REPO_DIR/app/launcher.sh" > "$APP/Contents/MacOS/launcher"
chmod 755 "$APP/Contents/MacOS/launcher"
cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>CFBundleName</key><string>Rental Inbox</string>
	<key>CFBundleDisplayName</key><string>Rental Inbox</string>
	<key>CFBundleIdentifier</key><string>com.rental-inbox.dashboard</string>
	<key>CFBundleVersion</key><string>1.0</string>
	<key>CFBundlePackageType</key><string>APPL</string>
	<key>CFBundleExecutable</key><string>launcher</string>
	<key>LSUIElement</key><true/>
	<key>LSArchitecturePriority</key><array><string>arm64</string></array>
	<key>LSRequiresNativeExecution</key><true/>
</dict>
</plist>
PLIST
touch "$APP"
echo "installed: $APP"
echo "double-click it (or: open \"$APP\") — the dashboard opens at http://127.0.0.1:8377"

if [[ "$1" == "--dock" ]]; then
  if defaults read com.apple.dock persistent-apps 2>/dev/null | grep -q "Rental Inbox.app"; then
    echo "already in Dock"
  else
    defaults write com.apple.dock persistent-apps -array-add \
      "<dict><key>tile-data</key><dict><key>file-data</key><dict><key>_CFURLString</key><string>$APP</string><key>_CFURLStringType</key><integer>0</integer></dict></dict></dict>"
    killall Dock
    echo "added to Dock"
  fi
fi
