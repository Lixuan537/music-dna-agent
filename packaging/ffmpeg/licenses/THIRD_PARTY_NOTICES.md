# Third-party notices for bundled FFmpeg

Music DNA Agent installers may include a platform-native FFmpeg `9.0.1` executable built from the
unmodified upstream source together with unmodified LAME `3.100` for MP3 encoding.

- FFmpeg project: https://ffmpeg.org/
- FFmpeg copyright: the FFmpeg developers and contributors
- FFmpeg release license for this build: LGPL 2.1 or later
- LAME project: https://lame.sourceforge.io/
- LAME copyright: the LAME developers and contributors
- LAME license: LGPL

Release builds must omit `--enable-gpl` and `--enable-nonfree`. The final binary is checked using
`ffmpeg -buildconf`; a build containing either flag is rejected. Exact source archives, checksums,
binary checksums and configure flags are recorded in the accompanying platform manifest.

FFmpeg and LAME are provided without warranty. Music DNA Agent is not affiliated with either
upstream project. See `COPYING.LGPLv2.1`, `LAME_LICENSE.txt` and `SOURCE_INFO.md` for details.
