"""Local cloud-audio preparation tests without network access."""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import pytest

from music_dna_agent import audio_preparation
from music_dna_agent.audio_preparation import (
    AudioPreparationError,
    prepare_audio_for_cloud,
    resolve_ffmpeg_binary,
    select_target_bitrate,
    source_ffmpeg_relative_path,
)


def _executable(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"fixture")
    path.chmod(0o755)
    return path


def test_resolver_prefers_pyinstaller_bundled_ffmpeg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundled = _executable(tmp_path / "bundle" / "resources" / "ffmpeg" / "ffmpeg")
    configured = _executable(tmp_path / "configured-ffmpeg")
    monkeypatch.setattr(audio_preparation.sys, "_MEIPASS", str(tmp_path / "bundle"), raising=False)
    assert resolve_ffmpeg_binary(
        project_root=tmp_path / "project",
        environ={"MUSIC_DNA_FFMPEG_PATH": str(configured), "PATH": ""},
    ) == bundled.resolve()


def test_resolver_uses_configured_then_project_then_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delattr(audio_preparation.sys, "_MEIPASS", raising=False)
    configured = _executable(tmp_path / "configured")
    assert resolve_ffmpeg_binary(
        project_root=tmp_path / "project",
        environ={"MUSIC_DNA_FFMPEG_PATH": str(configured), "PATH": ""},
    ) == configured.resolve()
    project_binary = _executable(
        tmp_path / "project" / source_ffmpeg_relative_path()
    )
    assert resolve_ffmpeg_binary(
        project_root=tmp_path / "project", environ={"PATH": ""}
    ) == project_binary.resolve()
    project_binary.unlink()
    path_binary = _executable(tmp_path / "bin" / "ffmpeg")
    assert resolve_ffmpeg_binary(
        project_root=tmp_path / "project", environ={"PATH": str(path_binary.parent)}
    ) == path_binary.resolve()


@pytest.mark.parametrize(
    ("platform_name", "machine", "expected"),
    [
        ("darwin", "x86_64", "resources/ffmpeg/macos-x86_64/ffmpeg"),
        ("darwin", "arm64", "resources/ffmpeg/macos-arm64/ffmpeg"),
        ("win32", "AMD64", "resources/ffmpeg/windows-x64/ffmpeg.exe"),
    ],
)
def test_source_ffmpeg_layout_maps_each_release_platform(
    platform_name: str, machine: str, expected: str
) -> None:
    assert str(
        source_ffmpeg_relative_path(platform_name=platform_name, machine=machine)
    ) == expected


def test_bundled_runtime_never_falls_back_to_system_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(audio_preparation.sys, "_MEIPASS", str(tmp_path / "bundle"), raising=False)
    system_binary = _executable(tmp_path / "bin" / "ffmpeg")
    with pytest.raises(AudioPreparationError) as caught:
        resolve_ffmpeg_binary(environ={"PATH": str(system_binary.parent)})
    assert caught.value.code == "FFMPEG_UNAVAILABLE"


def test_resolver_fails_safely_when_ffmpeg_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delattr(audio_preparation.sys, "_MEIPASS", raising=False)
    with pytest.raises(AudioPreparationError) as caught:
        resolve_ffmpeg_binary(project_root=tmp_path, environ={"PATH": ""})
    assert caught.value.code == "FFMPEG_UNAVAILABLE"


def test_small_supported_mp3_is_returned_without_transcoding() -> None:
    original = b"small-private-audio"
    with prepare_audio_for_cloud(
        audio_bytes=original,
        file_name="song.mp3",
        max_audio_size_bytes=100,
        supported_audio_formats=["mp3"],
        duration_seconds=180,
    ) as prepared:
        assert prepared.audio_bytes is original
        assert prepared.was_transcoded is False
        assert prepared.sha256 == hashlib.sha256(original).hexdigest()


def _fake_successful_ffmpeg(output_size: int = 700):
    captured: dict[str, Path] = {}

    def run(command, **_kwargs):
        captured["input"] = Path(command[command.index("-i") + 1])
        captured["output"] = Path(command[-1])
        captured["output"].write_bytes(b"ID3" + b"a" * (output_size - 3))
        return subprocess.CompletedProcess(command, 0)

    return captured, run


@pytest.mark.parametrize(
    ("file_name", "source_size", "expected_reason"),
    [
        ("song.mp3", 1_200_000, "too_large"),
        ("song.flac", 500_000, "unsupported_cloud_format"),
        ("song.ogg", 500_000, "unsupported_cloud_format"),
    ],
)
def test_large_or_unsupported_audio_is_transcoded_and_cleaned(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    file_name: str,
    source_size: int,
    expected_reason: str,
) -> None:
    original = b"o" * source_size
    original_hash = hashlib.sha256(original).hexdigest()
    captured, fake_run = _fake_successful_ffmpeg()
    monkeypatch.setattr(audio_preparation.subprocess, "run", fake_run)
    monkeypatch.setattr(audio_preparation, "_safe_duration", lambda *_args: 60.0)
    with prepare_audio_for_cloud(
        audio_bytes=original,
        file_name=file_name,
        max_audio_size_bytes=1_000_000,
        supported_audio_formats=["mp3", "m4a"],
        duration_seconds=60,
        ffmpeg_binary=tmp_path / "ffmpeg",
    ) as prepared:
        temporary_path = prepared.prepared_path
        assert prepared.was_transcoded
        assert prepared.reason == expected_reason
        assert prepared.prepared_format == "mp3"
        assert prepared.prepared_size_bytes == 700
        assert prepared.sha256 == hashlib.sha256(prepared.audio_bytes).hexdigest()
        assert temporary_path and temporary_path.exists()
        assert hashlib.sha256(original).hexdigest() == original_hash
    assert temporary_path and not temporary_path.exists()
    assert not captured["input"].exists()


def test_bitrate_selection_uses_highest_safe_option_and_has_floor() -> None:
    assert select_target_bitrate(30, 1_000_000) == 160
    assert select_target_bitrate(60, 1_000_000) == 96
    with pytest.raises(AudioPreparationError) as caught:
        select_target_bitrate(600, 1_000_000)
    assert caught.value.code == "AUDIO_CANNOT_BE_OPTIMIZED"


@pytest.mark.parametrize("failure", ["process", "timeout", "empty", "oversized", "corrupt"])
def test_preparation_failures_are_safe_and_cleanup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
) -> None:
    captured: dict[str, Path] = {}

    def fake_run(command, **_kwargs):
        captured["input"] = Path(command[command.index("-i") + 1])
        output = Path(command[-1])
        captured["output"] = output
        if failure == "process":
            raise subprocess.CalledProcessError(1, command, stderr=b"private path")
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, 1, stderr=b"private path")
        data = b"" if failure == "empty" else b"broken"
        if failure == "oversized":
            data = b"ID3" + b"x" * 950_000
        output.write_bytes(data)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(audio_preparation.subprocess, "run", fake_run)
    monkeypatch.setattr(audio_preparation, "_safe_duration", lambda *_args: 60.0)
    with pytest.raises(AudioPreparationError) as caught:
        with prepare_audio_for_cloud(
            audio_bytes=b"o" * 1_200_000,
            file_name="song.mp3",
            max_audio_size_bytes=1_000_000,
            supported_audio_formats=["mp3"],
            duration_seconds=60,
            ffmpeg_binary=tmp_path / "ffmpeg",
        ):
            pass
    assert caught.value.code in {
        "AUDIO_PREPARATION_FAILED",
        "AUDIO_CANNOT_BE_OPTIMIZED",
    }
    assert "private path" not in str(caught.value)
    assert not captured["input"].exists()
    if "output" in captured:
        assert not captured["output"].exists()
