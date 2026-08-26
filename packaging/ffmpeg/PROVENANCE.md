# FFmpeg distribution provenance

## Approved source baseline

- FFmpeg: `9.0.1`
- Source: `https://ffmpeg.org/releases/ffmpeg-9.0.1.tar.xz`
- Source SHA-256: `cf38e0e28c7e5605942c4a77755349b0145804a397af37eb1fb4c77cb237f635`
- Upstream license baseline: LGPL 2.1 or later when built without `--enable-gpl` and
  `--enable-nonfree`
- LAME: `3.100`
- Source: `https://downloads.sourceforge.net/project/lame/lame/3.100/lame-3.100.tar.gz`
- Source SHA-256: `ddfe36cab873794038ae2c1210557ad34857a4b6bdc515785d1da9e175b1da1e`
- LAME license: LGPL; only the encoder library may be enabled

Official references:

- `https://ffmpeg.org/legal.html`
- `https://ffmpeg.org/download.html`
- `https://ffmpeg.org/general.html#LAME`
- `https://lame.sourceforge.io/license.txt`

## Required configure policy

Every release build must:

- omit `--enable-gpl`
- omit `--enable-nonfree`
- use `--disable-debug --disable-doc --disable-ffplay --disable-ffprobe`
- use `--disable-network`
- enable `libmp3lame` only for MP3 encoding
- exclude GPL LAME decoding code
- record the complete configure line produced by `ffmpeg -buildconf`
- package the exact corresponding FFmpeg and LAME sources with the Release source offer

## Binary release gate

The following table intentionally remains blocked until native CI builds exist. Do not replace
`PENDING` with a value copied from another distributor.

| Platform | Architecture | Binary | SHA-256 | Configure audit | Status |
|---|---|---|---|---|---|
| macOS | x86_64 | `resources/ffmpeg/macos-x86_64/ffmpeg` | PENDING | PENDING | BLOCKED |
| macOS | arm64 | `resources/ffmpeg/macos-arm64/ffmpeg` | PENDING | PENDING | BLOCKED |
| Windows | x64 | `resources/ffmpeg/windows-x64/ffmpeg.exe` | PENDING | PENDING | BLOCKED |

The project may not publish a tag while any row is blocked. Homebrew FFmpeg is not an acceptable
substitute. This document is an engineering record, not legal advice; final distribution should be
reviewed against FFmpeg's current legal checklist.

## Reproducible build and verification entry points

- macOS native build: `packaging/ffmpeg/build-macos.sh x86_64|arm64`
- Windows x64 native build: `packaging/ffmpeg/build-windows.ps1`
- pinned-source checksum gate: `packaging/ffmpeg/verify_source.py`
- binary, architecture, buildconf and MP3 smoke gate:
  `packaging/ffmpeg/verify_binary.py`
- machine-readable release record: `packaging/ffmpeg/manifest.json`

Each build runs in a temporary directory and records its verified binary SHA-256 and build metadata
into the platform copy of the manifest. The tracked source manifest remains `PENDING` until a native
runner produces and verifies that platform binary. No project source patches are applied to FFmpeg
or LAME by these scripts.
