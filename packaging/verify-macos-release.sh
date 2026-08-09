#!/bin/sh
set -eu

if [ "$#" -ne 1 ] || [ ! -f "$1" ]; then
  echo "Usage: $0 path/to/Music-DNA-Agent-*.dmg" >&2
  exit 1
fi

dmg_path="$1"
mount_dir="$(mktemp -d "${TMPDIR:-/tmp}/music-dna-agent-verify.XXXXXX")"
port_file="$(mktemp "${TMPDIR:-/tmp}/music-dna-agent-port.XXXXXX")"
server_log="$(mktemp "${TMPDIR:-/tmp}/music-dna-agent-server.XXXXXX")"
server_pid=""

cleanup() {
  if [ -n "$server_pid" ] && kill -0 "$server_pid" >/dev/null 2>&1; then
    kill "$server_pid" >/dev/null 2>&1 || true
    wait "$server_pid" >/dev/null 2>&1 || true
  fi
  hdiutil detach "$mount_dir" -quiet >/dev/null 2>&1 || true
  rmdir "$mount_dir" >/dev/null 2>&1 || true
  rm -f "$port_file" "$server_log"
}
trap cleanup EXIT INT TERM

# Verify the image once explicitly. On some Intel macOS versions, hdiutil's
# implicit second verification during attach can stall indefinitely.
hdiutil verify "$dmg_path" >/dev/null
hdiutil attach "$dmg_path" -nobrowse -readonly -noverify \
  -mountpoint "$mount_dir" -quiet

app_path="$mount_dir/Music DNA Agent.app"
applications_link="$mount_dir/Applications"
executable="$app_path/Contents/MacOS/Music DNA Agent"
server_executable="$app_path/Contents/MacOS/Music DNA Agent Server"

test -d "$app_path"
test -L "$applications_link"
test "$(readlink "$applications_link")" = "/Applications"
test -f "$mount_dir/安装说明 Installation Guide.txt"
test -x "$executable"
test -x "$server_executable"
codesign --verify --deep --strict "$app_path"

case "$(uname -m)" in
  x86_64)
    file "$executable" | grep -q "x86_64"
    file "$server_executable" | grep -q "x86_64"
    ;;
  arm64)
    file "$executable" | grep -q "arm64"
    file "$server_executable" | grep -q "arm64"
    ;;
  *) echo "Unsupported verification architecture: $(uname -m)" >&2; exit 1 ;;
esac

MUSIC_DNA_AGENT_SKIP_BROWSER=1 \
MUSIC_DNA_AGENT_PORT_FILE="$port_file" \
  "$server_executable" >"$server_log" 2>&1 &
server_pid=$!

attempt=1
service_ready=0
while [ "$attempt" -le 60 ]; do
  if ! kill -0 "$server_pid" >/dev/null 2>&1; then
    echo "Bundled background service stopped before becoming ready." >&2
    cat "$server_log" >&2
    exit 1
  fi
  if [ -s "$port_file" ]; then
    service_url="$(cat "$port_file")"
    if [ -n "$service_url" ] && \
      curl --fail --silent --max-time 1 "$service_url/_stcore/health" | grep -q '^ok$'; then
      service_ready=1
      break
    fi
  fi
  attempt=$((attempt + 1))
  sleep 1
done

if [ "$service_ready" -ne 1 ]; then
  echo "Bundled background service did not become healthy within 60 seconds." >&2
  cat "$server_log" >&2
  exit 1
fi

echo "Verified macOS installer: $dmg_path"
