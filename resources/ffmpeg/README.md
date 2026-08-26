# Audited FFmpeg release resources

Do not place Homebrew, PATH-discovered or otherwise unaudited binaries here.

The release layout is:

```text
resources/ffmpeg/
  macos-x86_64/ffmpeg + manifest.json
  macos-arm64/ffmpeg + manifest.json
  windows-x64/ffmpeg.exe + manifest.json
```

Each installer contains only its own platform binary. A tag build fails when its matching binary is
absent. Before adding a binary, complete `packaging/ffmpeg/PROVENANCE.md` with the exact binary
SHA-256, `ffmpeg -version` output, configure flags and corresponding source archive.

The installed application also carries `resources/ffmpeg/licenses/` with LGPL, LAME, notice and
source-reproduction materials. Build and verification instructions live under `packaging/ffmpeg/`.

No FFmpeg binary is committed at this checkpoint because three-platform source builds and their
license package have not yet passed CI and clean-machine validation.
