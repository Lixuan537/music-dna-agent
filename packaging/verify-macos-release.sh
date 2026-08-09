#!/bin/sh
set -eu

if [ "$#" -ne 1 ] || [ ! -f "$1" ]; then
  echo "Usage: $0 path/to/Music-DNA-Agent-*.dmg" >&2
  exit 1
fi

dmg_path="$1"
mount_dir="$(mktemp -d "${TMPDIR:-/tmp}/music-dna-agent-verify.XXXXXX")"

cleanup() {
  hdiutil detach "$mount_dir" -quiet >/dev/null 2>&1 || true
  rmdir "$mount_dir" >/dev/null 2>&1 || true
}
trap cleanup EXIT INT TERM

hdiutil attach "$dmg_path" -nobrowse -readonly -mountpoint "$mount_dir" -quiet

app_path="$mount_dir/Music DNA Agent.app"
applications_link="$mount_dir/Applications"
executable="$app_path/Contents/MacOS/Music DNA Agent"

test -d "$app_path"
test -L "$applications_link"
test "$(readlink "$applications_link")" = "/Applications"
test -f "$mount_dir/安装说明 Installation Guide.txt"
codesign --verify --deep --strict "$app_path"

case "$(uname -m)" in
  x86_64) file "$executable" | grep -q "x86_64" ;;
  arm64) file "$executable" | grep -q "arm64" ;;
  *) echo "Unsupported verification architecture: $(uname -m)" >&2; exit 1 ;;
esac

echo "Verified macOS installer: $dmg_path"
