#!/bin/bash
# Build the local Mac app and register the loopback-only server at login.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
source_dir="$root/dashboard/macos"
python="${VIRTUAL_ENV:-$root/.venv}/bin/python"
app="$HOME/Applications/Garmin Dashboard.app"
build="$(mktemp -d)"
bundle="$build/Garmin Dashboard.app"
"$python" -c 'import streamlit, pandas, plotly'
if [[ -e "$app" ]] && [[ "$(plutil -extract CFBundleIdentifier raw "$app/Contents/Info.plist")" != "com.garmin.dashboard.local" ]]; then
    echo "An unrelated app exists at the install path." >&2
    exit 1
fi
mkdir -p "$bundle/Contents/MacOS" "$bundle/Contents/Resources" "$build/Dashboard.iconset"
cp "$source_dir/Info.plist" "$bundle/Contents/Info.plist"
xcrun swiftc -target "$(uname -m)-apple-macos14" -O -parse-as-library "$source_dir/Main.swift" -o "$bundle/Contents/MacOS/Dashboard"
xcrun swift "$source_dir/Icon.swift" "$build/Dashboard.iconset"
iconutil -c icns "$build/Dashboard.iconset" -o "$bundle/Contents/Resources/Dashboard.icns"
codesign --force --sign - "$bundle"
codesign --verify --strict "$bundle"
mkdir -p "$HOME/Applications" "$HOME/Library/LaunchAgents"
ditto "$bundle" "$app"
codesign --verify --strict "$app"
"$python" -I "$root/start.py" --install --no-open
echo "Ready · $app"
