# FFmpeg and LAME source information

The Music DNA Agent `v0.3.0-beta.1` build foundation uses these exact upstream sources:

## FFmpeg

- Version: `9.0.1`
- Archive: `https://ffmpeg.org/releases/ffmpeg-9.0.1.tar.xz`
- SHA-256: `cf38e0e28c7e5605942c4a77755349b0145804a397af37eb1fb4c77cb237f635`

## LAME

- Version: `3.100`
- Archive: `https://downloads.sourceforge.net/project/lame/lame/3.100/lame-3.100.tar.gz`
- SHA-256: `ddfe36cab873794038ae2c1210557ad34857a4b6bdc515785d1da9e175b1da1e`

No source modifications or patches are applied by the current build scripts. The native build
instructions are:

- macOS: `packaging/ffmpeg/build-macos.sh`
- Windows x64/MSYS2: `packaging/ffmpeg/build-windows.ps1` and
  `packaging/ffmpeg/build-windows-msys2.sh`

Each script downloads only the pinned URLs, verifies the archive SHA-256 before extraction, builds
LAME as a static dependency, builds FFmpeg without GPL/nonfree flags, and verifies the resulting
binary. The generated platform manifest records the complete configure flags and binary SHA-256.

Recipients can obtain the corresponding source from the URLs above and reproduce the build using
the included scripts. If an upstream URL becomes unavailable, a Release must stop until an
equivalent source-delivery method is reviewed; the build must not silently switch to `latest` or an
unverified mirror.
