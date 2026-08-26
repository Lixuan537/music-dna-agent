#!/usr/bin/env bash
set -euo pipefail

readonly FFMPEG_VERSION="9.0.1"
readonly FFMPEG_URL="https://ffmpeg.org/releases/ffmpeg-9.0.1.tar.xz"
readonly FFMPEG_SHA256="cf38e0e28c7e5605942c4a77755349b0145804a397af37eb1fb4c77cb237f635"
readonly LAME_VERSION="3.100"
readonly LAME_URL="https://downloads.sourceforge.net/project/lame/lame/3.100/lame-3.100.tar.gz"
readonly LAME_SHA256="ddfe36cab873794038ae2c1210557ad34857a4b6bdc515785d1da9e175b1da1e"

if [[ "${MSYSTEM:-}" != "MINGW64" ]] || [[ "$(uname -m)" != "x86_64" ]]; then
  echo "Windows Release FFmpeg requires a native MSYS2 MINGW64 x86_64 shell." >&2
  exit 1
fi

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
for command in curl tar make gcc ar ranlib strip x86_64-w64-mingw32-gcc nasm python pkg-config; do
  command -v "$command" >/dev/null || { echo "Missing MSYS2 build tool: $command" >&2; exit 1; }
done
for mingw_tool in gcc ar ranlib strip; do
  mingw_tool_path="$(which "$mingw_tool")"
  case "$mingw_tool_path" in
    /mingw64/bin/*) ;;
    *) echo "Invalid MINGW64 tool path for $mingw_tool: $mingw_tool_path" >&2; exit 1 ;;
  esac
  echo "MINGW64_TOOL=$mingw_tool_path"
  "$mingw_tool" --version
done
python --version
which python
pkg-config --version
nasm -v

build_root="$(mktemp -d -t music-dna-ffmpeg-windows.XXXXXX)"
trap 'rm -rf "$build_root"' EXIT INT TERM
prefix="$build_root/prefix"
mkdir -p "$prefix"

curl --fail --location --proto '=https' --output "$build_root/ffmpeg.tar.xz" "$FFMPEG_URL"
curl --fail --location --proto '=https' --output "$build_root/lame.tar.gz" "$LAME_URL"
python "$repo_root/packaging/ffmpeg/verify_source.py" \
  "$build_root/ffmpeg.tar.xz" "$FFMPEG_SHA256"
python "$repo_root/packaging/ffmpeg/verify_source.py" \
  "$build_root/lame.tar.gz" "$LAME_SHA256"

tar -xf "$build_root/lame.tar.gz" -C "$build_root"
pushd "$build_root/lame-$LAME_VERSION" >/dev/null
./configure \
  --host=x86_64-w64-mingw32 \
  --prefix="$prefix" \
  --disable-frontend \
  --disable-shared \
  --enable-static
make -j"${NUMBER_OF_PROCESSORS:-2}"
make install
popd >/dev/null

lame_static_library="$prefix/lib/libmp3lame.a"
lame_header="$prefix/include/lame/lame.h"
[[ -f "$lame_static_library" ]] || {
  echo "LAME static library was not installed: $lame_static_library" >&2
  exit 1
}
[[ -f "$lame_header" ]] || {
  echo "LAME public header was not installed: $lame_header" >&2
  exit 1
}
echo "LAME_LIBRARY=$lame_static_library"
echo "LAME_HEADER=$lame_header"

tar -xf "$build_root/ffmpeg.tar.xz" -C "$build_root"
pushd "$build_root/ffmpeg-$FFMPEG_VERSION" >/dev/null
if ! ./configure \
  --prefix="$prefix" \
  --target-os=mingw32 \
  --arch=x86_64 \
  --cross-prefix=x86_64-w64-mingw32- \
  --ar=ar \
  --ranlib=ranlib \
  --strip=strip \
  --disable-shared \
  --enable-static \
  --disable-debug \
  --disable-doc \
  --disable-ffplay \
  --disable-ffprobe \
  --disable-network \
  --disable-autodetect \
  --enable-libmp3lame \
  --extra-cflags="-O2 -I$prefix/include" \
  --extra-ldflags="-L$prefix/lib"; then
  echo "FFmpeg configure failed. Safe config.log tail follows." >&2
  if [[ -f "ffbuild/config.log" ]]; then
    tail -n 80 "ffbuild/config.log" >&2
  fi
  exit 1
fi
make -j"${NUMBER_OF_PROCESSORS:-2}"
popd >/dev/null

output_dir="$repo_root/resources/ffmpeg/windows-x64"
mkdir -p "$output_dir"
cp "$build_root/ffmpeg-$FFMPEG_VERSION/ffmpeg.exe" "$output_dir/ffmpeg.exe"
cp "$repo_root/packaging/ffmpeg/manifest.json" "$output_dir/manifest.json"
echo "Built FFmpeg for Windows x64; native PowerShell verification is required next."
