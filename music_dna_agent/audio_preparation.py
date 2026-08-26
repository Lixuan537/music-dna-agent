"""Local, temporary audio preparation for cloud AI analysis."""

from __future__ import annotations

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from music_dna_agent.acoustic import analyze_audio_bytes

BITRATE_OPTIONS_KBPS = (160, 128, 112, 96)
OUTPUT_SAFETY_RATIO = 0.92
TRANSCODE_TIMEOUT_SECONDS = 180


class AudioPreparationError(Exception):
    """Safe user-facing preparation error without subprocess details."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class PreparedAudio:
    original_name: str
    original_size_bytes: int
    original_format: str
    audio_bytes: bytes
    prepared_name: str
    prepared_size_bytes: int
    prepared_format: str
    sha256: str
    bitrate_kbps: int | None
    duration_seconds: float | None
    was_transcoded: bool
    reason: str | None
    prepared_path: Path | None = None
    cleanup_required: bool = False

    @classmethod
    def direct(
        cls, audio_bytes: bytes, file_name: str, duration_seconds: float | None
    ) -> PreparedAudio:
        suffix = Path(file_name).suffix.lower().removeprefix(".")
        return cls(
            original_name=Path(file_name).name,
            original_size_bytes=len(audio_bytes),
            original_format=suffix,
            audio_bytes=audio_bytes,
            prepared_name=Path(file_name).name,
            prepared_size_bytes=len(audio_bytes),
            prepared_format=suffix,
            sha256=hashlib.sha256(audio_bytes).hexdigest(),
            bitrate_kbps=None,
            duration_seconds=duration_seconds,
            was_transcoded=False,
            reason=None,
        )


def _binary_name() -> str:
    return "ffmpeg.exe" if os.name == "nt" else "ffmpeg"


def source_ffmpeg_relative_path(
    *, platform_name: str | None = None, machine: str | None = None
) -> Path:
    active_platform = platform_name or sys.platform
    active_machine = (machine or platform.machine()).lower()
    if active_platform == "darwin":
        architecture = "arm64" if active_machine == "arm64" else "x86_64"
        return Path("resources") / "ffmpeg" / f"macos-{architecture}" / "ffmpeg"
    if active_platform == "win32":
        return Path("resources") / "ffmpeg" / "windows-x64" / "ffmpeg.exe"
    return Path("resources") / "ffmpeg" / _binary_name()


def resolve_ffmpeg_binary(
    *, project_root: Path | None = None, environ: dict[str, str] | None = None
) -> Path:
    """Resolve bundled ffmpeg first; PATH is development-only fallback."""
    environment = os.environ if environ is None else environ
    binary_name = _binary_name()
    bundled_root = getattr(sys, "_MEIPASS", None)
    if bundled_root:
        bundled = Path(bundled_root) / "resources" / "ffmpeg" / binary_name
        if bundled.is_file() and os.access(bundled, os.X_OK):
            return bundled.resolve()
        raise AudioPreparationError(
            "FFMPEG_UNAVAILABLE", "Audio optimization is unavailable on this installation."
        )
    candidates: list[Path] = []
    configured = environment.get("MUSIC_DNA_FFMPEG_PATH", "").strip()
    if configured:
        candidates.append(Path(configured).expanduser())
    root = project_root or Path(__file__).resolve().parents[1]
    candidates.append(root / source_ffmpeg_relative_path())
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate.resolve()
    system_binary = shutil.which(binary_name, path=environment.get("PATH"))
    if system_binary:
        return Path(system_binary).resolve()
    raise AudioPreparationError(
        "FFMPEG_UNAVAILABLE", "Audio optimization is unavailable on this installation."
    )


def needs_cloud_preparation(
    *,
    audio_size_bytes: int,
    file_name: str,
    max_audio_size_bytes: int,
    supported_audio_formats: list[str],
) -> tuple[bool, str | None]:
    suffix = Path(file_name).suffix.lower().removeprefix(".")
    supported = {item.lower().removeprefix(".") for item in supported_audio_formats}
    if suffix not in supported:
        return True, "unsupported_cloud_format"
    if audio_size_bytes > max_audio_size_bytes:
        return True, "too_large"
    return False, None


def select_target_bitrate(duration_seconds: float, max_audio_size_bytes: int) -> int:
    if duration_seconds <= 0:
        raise AudioPreparationError("INVALID_AUDIO", "Audio duration is invalid.")
    target_bytes = int(max_audio_size_bytes * OUTPUT_SAFETY_RATIO)
    container_margin = 128_000
    for bitrate in BITRATE_OPTIONS_KBPS:
        estimated_bytes = int(duration_seconds * bitrate * 1000 / 8) + container_margin
        if estimated_bytes <= target_bytes:
            return bitrate
    raise AudioPreparationError(
        "AUDIO_CANNOT_BE_OPTIMIZED",
        "The audio is too long to optimize safely for cloud analysis.",
    )


def _safe_duration(audio_bytes: bytes, file_name: str) -> float:
    try:
        return analyze_audio_bytes(audio_bytes, file_name)[1].duration_seconds
    except Exception:
        raise AudioPreparationError("INVALID_AUDIO", "Audio content is invalid.") from None


@contextmanager
def prepare_audio_for_cloud(
    *,
    audio_bytes: bytes,
    file_name: str,
    max_audio_size_bytes: int,
    supported_audio_formats: list[str],
    duration_seconds: float | None = None,
    ffmpeg_binary: Path | None = None,
    timeout_seconds: int = TRANSCODE_TIMEOUT_SECONDS,
) -> Iterator[PreparedAudio]:
    """Yield direct audio or a validated temporary full-song MP3 copy."""
    if not audio_bytes:
        raise AudioPreparationError("INVALID_AUDIO", "Audio content is empty.")
    must_prepare, reason = needs_cloud_preparation(
        audio_size_bytes=len(audio_bytes),
        file_name=file_name,
        max_audio_size_bytes=max_audio_size_bytes,
        supported_audio_formats=supported_audio_formats,
    )
    if not must_prepare:
        yield PreparedAudio.direct(audio_bytes, file_name, duration_seconds)
        return

    measured_duration = duration_seconds or _safe_duration(audio_bytes, file_name)
    bitrate = select_target_bitrate(measured_duration, max_audio_size_bytes)
    executable = ffmpeg_binary or resolve_ffmpeg_binary()
    original_hash = hashlib.sha256(audio_bytes).hexdigest()
    suffix = Path(file_name).suffix.lower() or ".audio"
    with tempfile.TemporaryDirectory(prefix="music-dna-ai-audio-") as temporary_directory:
        directory = Path(temporary_directory)
        input_path = directory / f"input{suffix}"
        output_path = directory / "prepared.mp3"
        input_path.write_bytes(audio_bytes)
        command = [
            str(executable),
            "-hide_banner",
            "-loglevel",
            "error",
            "-nostdin",
            "-y",
            "-i",
            str(input_path),
            "-vn",
            "-map_metadata",
            "-1",
            "-codec:a",
            "libmp3lame",
            "-b:a",
            f"{bitrate}k",
            str(output_path),
        ]
        try:
            subprocess.run(
                command,
                check=True,
                capture_output=True,
                timeout=timeout_seconds,
            )
        except subprocess.TimeoutExpired:
            raise AudioPreparationError(
                "AUDIO_PREPARATION_FAILED", "Audio optimization timed out."
            ) from None
        except (OSError, subprocess.CalledProcessError):
            raise AudioPreparationError(
                "AUDIO_PREPARATION_FAILED", "Audio optimization failed."
            ) from None
        if not output_path.is_file() or output_path.stat().st_size <= 0:
            raise AudioPreparationError(
                "AUDIO_PREPARATION_FAILED", "Audio optimization produced no valid output."
            )
        prepared_bytes = output_path.read_bytes()
        target_bytes = int(max_audio_size_bytes * OUTPUT_SAFETY_RATIO)
        if len(prepared_bytes) > target_bytes:
            raise AudioPreparationError(
                "AUDIO_CANNOT_BE_OPTIMIZED",
                "The optimized audio still exceeds the cloud analysis limit.",
            )
        if not (
            prepared_bytes.startswith(b"ID3")
            or (len(prepared_bytes) > 1 and prepared_bytes[0] == 0xFF)
        ):
            raise AudioPreparationError(
                "AUDIO_PREPARATION_FAILED", "Optimized audio validation failed."
            )
        prepared_duration = _safe_duration(prepared_bytes, "prepared.mp3")
        tolerance = max(2.0, measured_duration * 0.02)
        if abs(prepared_duration - measured_duration) > tolerance:
            raise AudioPreparationError(
                "AUDIO_PREPARATION_FAILED", "Optimized audio duration validation failed."
            )
        if hashlib.sha256(audio_bytes).hexdigest() != original_hash:
            raise AudioPreparationError(
                "AUDIO_PREPARATION_FAILED", "Original audio integrity validation failed."
            )
        yield PreparedAudio(
            original_name=Path(file_name).name,
            original_size_bytes=len(audio_bytes),
            original_format=suffix.removeprefix("."),
            audio_bytes=prepared_bytes,
            prepared_name=f"{Path(file_name).stem}-ai-analysis.mp3",
            prepared_size_bytes=len(prepared_bytes),
            prepared_format="mp3",
            sha256=hashlib.sha256(prepared_bytes).hexdigest(),
            bitrate_kbps=bitrate,
            duration_seconds=prepared_duration,
            was_transcoded=True,
            reason=reason,
            prepared_path=output_path,
            cleanup_required=True,
        )
