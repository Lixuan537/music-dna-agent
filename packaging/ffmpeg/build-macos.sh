#!/usr/bin/env bash
set -euo pipefail

readonly FFMPEG_VERSION="9.0.1"
readonly FFMPEG_URL="https://ffmpeg.org/releases/ffmpeg-9.0.1.tar.xz"
readonly FFMPEG_SHA256="cf38e0e28c7e5605942c4a77755349b0145804a397af37eb1fb4c77cb237f635"
readonly LAME_VERSION="3.100"
readonly LAME_URL="https://downloads.sourceforge.net/project/lame/lame/3.100/lame-3.100.tar.gz"
readonly LAME_SHA256="ddfe36cab873794038ae2c1210557ad34857a4b6bdc515785d1da9e175b1da1e"

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
native_arch="$(uname -m)"
case "$native_arch" in
  x86_64) platform_key="macos-x86_64" ;;
  arm64) platform_key="macos-arm64" ;;
  *) echo "Unsupported native macOS architecture: $native_arch" >&2; exit 1 ;;
esac
requested_arch="${1:-$native_arch}"
if [[ "$requested_arch" != "$native_arch" ]]; then
  echo "Release FFmpeg must be built on its native macOS architecture." >&2
  exit 1
fi

required_commands=(curl tar make clang python3 pkg-config)
if [[ "$native_arch" == "x86_64" ]]; then
  required_commands+=(nasm)
fi
for command in "${required_commands[@]}"; do
  command -v "$command" >/dev/null || { echo "Missing build tool: $command" >&2; exit 1; }
done
clang --version
python3 --version
pkg-config --version
if [[ "$native_arch" == "x86_64" ]]; then
  nasm -v
fi

build_root="$(mktemp -d "${TMPDIR:-/tmp}/music-dna-ffmpeg-macos.XXXXXX")"
trap 'rm -rf "$build_root"' EXIT INT TERM
prefix="$build_root/prefix"
mkdir -p "$prefix"

curl --fail --location --proto '=https' --output "$build_root/ffmpeg.tar.xz" "$FFMPEG_URL"
curl --fail --location --proto '=https' --output "$build_root/lame.tar.gz" "$LAME_URL"
python3 "$repo_root/packaging/ffmpeg/verify_source.py" \
  "$build_root/ffmpeg.tar.xz" "$FFMPEG_SHA256"
python3 "$repo_root/packaging/ffmpeg/verify_source.py" \
  "$build_root/lame.tar.gz" "$LAME_SHA256"

tar -xf "$build_root/lame.tar.gz" -C "$build_root"
pushd "$build_root/lame-$LAME_VERSION" >/dev/null
CFLAGS="-O2 -arch $native_arch" LDFLAGS="-arch $native_arch" \
  ./configure --prefix="$prefix" --disable-shared --enable-static
make -j"$(sysctl -n hw.ncpu)"
make install
popd >/dev/null

tar -xf "$build_root/ffmpeg.tar.xz" -C "$build_root"
pushd "$build_root/ffmpeg-$FFMPEG_VERSION" >/dev/null
PKG_CONFIG_PATH="$prefix/lib/pkgconfig" ./configure \
  --prefix="$prefix" \
  --arch="$native_arch" \
  --cc=clang \
  --disable-shared \
  --enable-static \
  --disable-debug \
  --disable-doc \
  --disable-ffplay \
  --disable-ffprobe \
  --disable-network \
  --disable-autodetect \
  --enable-libmp3lame \
  --extra-cflags="-O2 -arch $native_arch -I$prefix/include" \
  --extra-ldflags="-arch $native_arch -L$prefix/lib"
make -j"$(sysctl -n hw.ncpu)"
popd >/dev/null

output_dir="$repo_root/resources/ffmpeg/$platform_key"
mkdir -p "$output_dir"
install -m 0755 "$build_root/ffmpeg-$FFMPEG_VERSION/ffmpeg" "$output_dir/ffmpeg"
cp "$repo_root/packaging/ffmpeg/manifest.json" "$output_dir/manifest.json"
python3 "$repo_root/packaging/ffmpeg/verify_binary.py" \
  "$output_dir/ffmpeg" \
  --manifest "$output_dir/manifest.json" \
  --platform macos \
  --architecture "$native_arch" \
  --record-build

echo "Built audited FFmpeg for $platform_key"
