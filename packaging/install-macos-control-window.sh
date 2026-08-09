#!/bin/sh
set -eu

app_path="${1:-dist/Music DNA Agent.app}"
macos_dir="$app_path/Contents/MacOS"
launcher="$macos_dir/Music DNA Agent"
server="$macos_dir/Music DNA Agent Server"

if [ ! -d "$app_path" ] || [ ! -f "$launcher" ]; then
  echo "Missing PyInstaller app bundle: $app_path" >&2
  exit 1
fi

if [ ! -f "$server" ]; then
  mv "$launcher" "$server"
fi

xcrun clang -fobjc-arc -framework Cocoa \
  packaging/macos-control-window.m -o "$launcher"
chmod +x "$launcher" "$server"

# PyInstaller creates an ad-hoc signature. Re-sign after replacing the main
# executable so deep code-integrity verification remains valid.
codesign --force --deep --sign - "$app_path"
codesign --verify --deep --strict "$app_path"
