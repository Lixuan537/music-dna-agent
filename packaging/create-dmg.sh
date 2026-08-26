#!/bin/sh
set -eu

architecture="$(uname -m)"
case "$architecture" in
  x86_64) output_name="Music-DNA-Agent-v0.3.0-beta.1-macos-intel.dmg" ;;
  arm64) output_name="Music-DNA-Agent-v0.3.0-beta.1-macos-arm64.dmg" ;;
  *) echo "Unsupported macOS architecture: $architecture" >&2; exit 1 ;;
esac

app_path="dist/Music DNA Agent.app"
staging_dir="$(mktemp -d "${TMPDIR:-/tmp}/music-dna-agent-dmg.XXXXXX")"
output_path="release/$output_name"

cleanup() {
  rm -rf "$staging_dir"
}
trap cleanup EXIT INT TERM

if [ ! -d "$app_path" ]; then
  echo "Missing macOS app bundle: $app_path" >&2
  exit 1
fi

sh packaging/install-macos-control-window.sh "$app_path"

mkdir -p release
ditto "$app_path" "$staging_dir/Music DNA Agent.app"
ln -s /Applications "$staging_dir/Applications"
cp packaging/MAC_INSTALLATION.txt "$staging_dir/安装说明 Installation Guide.txt"

# hdiutil occasionally reports a transient "Resource busy" error on hosted
# Intel runners. Retry only the exact DMG creation step before failing.
attempt=1
while :; do
  rm -f "$output_path"
  if hdiutil create -volname "Music DNA Agent" -srcfolder "$staging_dir" \
    -ov -format UDZO "$output_path"; then
    break
  fi
  if [ "$attempt" -ge 3 ]; then
    echo "Failed to create DMG after $attempt attempts." >&2
    exit 1
  fi
  attempt=$((attempt + 1))
  sleep 3
done
