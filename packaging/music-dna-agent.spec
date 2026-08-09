# -*- mode: python ; coding: utf-8 -*-

import sys

from PyInstaller.utils.hooks import collect_all, collect_submodules

streamlit_data, streamlit_binaries, streamlit_hidden = collect_all("streamlit")
whisper_data, whisper_binaries, whisper_hidden = collect_all("faster_whisper")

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
    binaries=streamlit_binaries + whisper_binaries,
    datas=streamlit_data
    + whisper_data
    + [("../app.py", "."), ("../.streamlit/config.toml", ".streamlit")],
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
            "CFBundleShortVersionString": "0.2.2",
            "NSHighResolutionCapable": True,
        },
    )
