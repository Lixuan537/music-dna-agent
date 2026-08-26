"""Offline release-foundation tests for pinned FFmpeg builds."""

from __future__ import annotations

import hashlib
import json
import runpy
import struct
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
VERIFY_BINARY = runpy.run_path(str(PROJECT_ROOT / "packaging/ffmpeg/verify_binary.py"))
VERIFY_SOURCE = runpy.run_path(str(PROJECT_ROOT / "packaging/ffmpeg/verify_source.py"))
MANIFEST_PATH = PROJECT_ROOT / "packaging/ffmpeg/manifest.json"


def _mach_o(path: Path, cpu_type: int = 0x01000007) -> Path:
    path.write_bytes(b"\xcf\xfa\xed\xfe" + struct.pack("<I", cpu_type) + b"\0" * 256)
    path.chmod(0o755)
    return path


def _windows_pe(path: Path) -> Path:
    header = bytearray(512)
    header[:2] = b"MZ"
    struct.pack_into("<I", header, 0x3C, 0x80)
    header[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<H", header, 0x84, 0x8664)
    path.write_bytes(header)
    return path


def test_manifest_keeps_all_unbuilt_binary_hashes_pending() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert manifest["source"]["ffmpeg_version"] == "9.0.1"
    assert manifest["source"]["lame_version"] == "3.100"
    assert set(manifest["builds"]) == {"macos-x86_64", "macos-arm64", "windows-x64"}
    for entry in manifest["builds"].values():
        assert entry["binary_sha256"] is None
        assert entry["status"] == "PENDING"


def test_pinned_source_checksum_verification_fails_closed(tmp_path: Path) -> None:
    archive = tmp_path / "source.tar.xz"
    archive.write_bytes(b"pinned source fixture")
    expected = hashlib.sha256(archive.read_bytes()).hexdigest()

    VERIFY_SOURCE["verify_source"](archive, expected)
    with pytest.raises(ValueError, match="checksum mismatch"):
        VERIFY_SOURCE["verify_source"](archive, "0" * 64)


@pytest.mark.parametrize("flag", ["--enable-gpl", "--enable-nonfree"])
def test_forbidden_buildconf_is_rejected(flag: str) -> None:
    with pytest.raises(ValueError, match="Forbidden"):
        VERIFY_BINARY["parse_buildconf"](
            f"configuration:\n    --enable-libmp3lame\n    {flag}\n"
        )


def test_wrong_ffmpeg_version_is_rejected() -> None:
    for output in ("ffmpeg version 8.0", "ffmpeg version 9.0.10"):
        with pytest.raises(ValueError, match="exactly 9.0.1"):
            VERIFY_BINARY["parse_version"](output)


def test_binary_architecture_detection_rejects_mismatch(tmp_path: Path) -> None:
    intel = _mach_o(tmp_path / "ffmpeg")
    assert VERIFY_BINARY["detect_binary_architecture"](intel, "macos") == "x86_64"
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(MANIFEST_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(ValueError, match="Expected arm64 FFmpeg, found x86_64"):
        VERIFY_BINARY["verify_binary"](intel, manifest_path, "macos", "arm64")
    windows = _windows_pe(tmp_path / "ffmpeg.exe")
    assert VERIFY_BINARY["detect_binary_architecture"](windows, "windows") == "x86_64"


def test_valid_binary_metadata_and_manifest_path(monkeypatch, tmp_path: Path) -> None:
    binary = _mach_o(tmp_path / "ffmpeg")
    binary_sha = hashlib.sha256(binary.read_bytes()).hexdigest()
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    manifest["builds"]["macos-x86_64"].update(
        {"binary_sha256": binary_sha, "status": "VERIFIED"}
    )
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    def fake_run(_binary: Path, *arguments: str) -> str:
        if arguments == ("-version",):
            return "ffmpeg version 9.0.1 Copyright fixture"
        if arguments == ("-buildconf",):
            return "configuration:\n    --disable-network\n    --enable-libmp3lame\n"
        if arguments[-1:] == ("-encoders",):
            return " A....D libmp3lame MP3 encoder"
        raise AssertionError(arguments)

    verifier_globals = VERIFY_BINARY["verify_binary"].__globals__
    monkeypatch.setitem(verifier_globals, "_run", fake_run)
    monkeypatch.setitem(verifier_globals, "run_mp3_smoke", lambda _binary: None)
    result = VERIFY_BINARY["verify_binary"](
        binary, manifest_path, "macos", "x86_64"
    )

    assert result["binary_sha256"] == binary_sha
    assert result["architecture"] == "x86_64"
    assert result["ffmpeg_version"] == "9.0.1"
    assert result["lame_version"] == "3.100"
    assert result["gpl_enabled"] is False
    assert result["nonfree_enabled"] is False
    assert result["libmp3lame_available"] is True
    assert result["mp3_smoke"] == "PASS"
    assert result["manifest_status"] == "VERIFIED"


def test_mp3_smoke_checks_encoded_output_and_duration(monkeypatch, tmp_path: Path) -> None:
    binary = tmp_path / "ffmpeg"

    def fake_run(_binary: Path, *arguments: str) -> str:
        output = Path(arguments[-1])
        if output.suffix == ".mp3":
            output.write_bytes(b"ID3-fixture")
        elif output.suffix == ".wav":
            VERIFY_BINARY["_write_synthetic_wav"](output)
        return ""

    monkeypatch.setitem(VERIFY_BINARY["run_mp3_smoke"].__globals__, "_run", fake_run)
    VERIFY_BINARY["run_mp3_smoke"](binary)


def test_build_scripts_pin_sources_and_release_guards() -> None:
    scripts = "\n".join(
        (PROJECT_ROOT / path).read_text(encoding="utf-8")
        for path in (
            "packaging/ffmpeg/build-macos.sh",
            "packaging/ffmpeg/build-windows-msys2.sh",
        )
    )
    assert "ffmpeg-9.0.1" in scripts
    assert "lame/3.100" in scripts
    assert "cf38e0e28c7e5605942c4a77755349b0145804a397af37eb1fb4c77cb237f635" in scripts
    assert "ddfe36cab873794038ae2c1210557ad34857a4b6bdc515785d1da9e175b1da1e" in scripts
    assert "latest" not in scripts.lower()
    assert "--enable-gpl" not in scripts
    assert "--enable-nonfree" not in scripts
