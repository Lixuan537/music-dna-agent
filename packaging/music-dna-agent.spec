# -*- mode: python ; coding: utf-8 -*-

import json
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules
from music_dna_agent.release_config import PRODUCTION_GATEWAY_URL, validated_production_url

streamlit_data, streamlit_binaries, streamlit_hidden = collect_all("streamlit")
whisper_data, whisper_binaries, whisper_hidden = collect_all("faster_whisper")

if sys.platform == "darwin":
    ffmpeg_platform = "macos-arm64" if os.uname().machine == "arm64" else "macos-x86_64"
    ffmpeg_name = "ffmpeg"
elif sys.platform == "win32":
    ffmpeg_platform = "windows-x64"
    ffmpeg_name = "ffmpeg.exe"
else:
    ffmpeg_platform = ""
    ffmpeg_name = "ffmpeg"

ffmpeg_binaries = []
ffmpeg_datas = [("packaging/ffmpeg/licenses", "resources/ffmpeg/licenses")]
if ffmpeg_platform:
    ffmpeg_path = Path("resources/ffmpeg") / ffmpeg_platform / ffmpeg_name
    ffmpeg_manifest_path = ffmpeg_path.parent / "manifest.json"
    if ffmpeg_path.is_file():
        ffmpeg_binaries.append((str(ffmpeg_path.resolve()), "resources/ffmpeg"))
        if ffmpeg_manifest_path.is_file():
            ffmpeg_datas.append((str(ffmpeg_manifest_path.resolve()), "resources/ffmpeg"))
        elif os.environ.get("MUSIC_DNA_REQUIRE_BUNDLED_FFMPEG") == "1":
            raise SystemExit(f"Missing verified FFmpeg manifest: {ffmpeg_manifest_path}")
    elif os.environ.get("MUSIC_DNA_REQUIRE_BUNDLED_FFMPEG") == "1":
        raise SystemExit(f"Missing audited bundled FFmpeg: {ffmpeg_path}")

release_config_path = Path("build/release-config.json")
release_config_path.parent.mkdir(parents=True, exist_ok=True)
production_gateway_url = os.environ.get("MUSIC_DNA_PRODUCTION_GATEWAY_URL", "").strip()
require_production_config = os.environ.get("MUSIC_DNA_REQUIRE_PRODUCTION_CONFIG") == "1"
validated_gateway_url = validated_production_url(production_gateway_url)
if production_gateway_url and not validated_gateway_url:
    raise SystemExit("Invalid MUSIC_DNA_PRODUCTION_GATEWAY_URL for Desktop release build")
if require_production_config and not validated_gateway_url:
    raise SystemExit("Missing valid production Gateway URL for release build")
if require_production_config and validated_gateway_url != PRODUCTION_GATEWAY_URL:
    raise SystemExit(
        f"Release Gateway URL must be exactly {PRODUCTION_GATEWAY_URL}"
    )
release_config_path.write_text(
    json.dumps({"gateway_url": validated_gateway_url}),
    encoding="utf-8",
)

hidden_imports = sorted(
    set(
        streamlit_hidden
        + whisper_hidden
        + collect_submodules("music_dna_agent")
        + ["docx", "openai"]
    )
)

a = Analysis(
    ["../desktop_launcher.py"],
    pathex=[".."],
    binaries=streamlit_binaries + whisper_binaries + ffmpeg_binaries,
    datas=streamlit_data
    + whisper_data
    + ffmpeg_datas
    + [
        ("../app.py", "."),
        ("../.streamlit/config.toml", ".streamlit"),
        (str(release_config_path.resolve()), "."),
    ],
    hiddenimports=hidden_imports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["pytest", "ruff"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Music DNA Agent",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Music DNA Agent",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Music DNA Agent.app",
        bundle_identifier="com.musicdnaagent.desktop",
        info_plist={
            "CFBundleName": "Music DNA Agent",
            "CFBundleDisplayName": "Music DNA Agent",
            "CFBundleShortVersionString": "0.3.0",
            "NSHighResolutionCapable": True,
        },
    )
