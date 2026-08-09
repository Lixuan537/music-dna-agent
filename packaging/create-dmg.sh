#!/bin/sh
set -eu

architecture="$(uname -m)"
case "$architecture" in
  x86_64) output_name="Music-DNA-Agent-Intel.dmg" ;;
  arm64) output_name="Music-DNA-Agent-Apple-Silicon.dmg" ;;
  *) echo "Unsupported macOS architecture: $architecture" >&2; exit 1 ;;
esac

mkdir -p release
hdiutil create -volname "Music DNA Agent" -srcfolder "dist/Music DNA Agent.app" \
  -ov -format UDZO "release/$output_name"
