"""Validate an audited FFmpeg binary and perform an isolated MP3 smoke test."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import struct
import subprocess
import tempfile
import wave
from datetime import datetime, timezone
from pathlib import Path

FFMPEG_VERSION = "9.0.1"
FORBIDDEN_FLAGS = {"--enable-gpl", "--enable-nonfree"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_version(output: str) -> None:
    first_line = output.splitlines()[0] if output.splitlines() else ""
    if not re.match(rf"^ffmpeg version {re.escape(FFMPEG_VERSION)}(?:\s|$)", first_line):
        raise ValueError(f"FFmpeg version must be exactly {FFMPEG_VERSION}.")


def parse_buildconf(output: str) -> list[str]:
    flags = [line.strip() for line in output.splitlines() if line.strip().startswith("--")]
    forbidden = sorted(flag for flag in flags if flag in FORBIDDEN_FLAGS)
    if forbidden:
        raise ValueError(f"Forbidden FFmpeg configure flag: {forbidden[0]}")
    if "--enable-libmp3lame" not in flags:
        raise ValueError("FFmpeg binary does not enable libmp3lame.")
    return flags


def detect_binary_architecture(path: Path, expected_platform: str) -> str:
    header = path.read_bytes()[:4096]
    if expected_platform == "windows":
        if header[:2] != b"MZ" or len(header) < 64:
            raise ValueError("FFmpeg binary is not a Windows PE executable.")
        pe_offset = struct.unpack_from("<I", header, 0x3C)[0]
        if len(header) < pe_offset + 6 or header[pe_offset : pe_offset + 4] != b"PE\0\0":
            raise ValueError("FFmpeg binary has an invalid PE header.")
        machine = struct.unpack_from("<H", header, pe_offset + 4)[0]
        if machine != 0x8664:
            raise ValueError("Windows FFmpeg binary is not x86_64.")
        return "x86_64"
    if expected_platform == "macos":
        if len(header) < 8:
            raise ValueError("FFmpeg binary has an invalid Mach-O header.")
        magic = struct.unpack_from(">I", header, 0)[0]
        if magic == 0xCFFAEDFE:
            cpu_type = struct.unpack_from("<I", header, 4)[0]
        elif magic == 0xFEEDFACF:
            cpu_type = struct.unpack_from(">I", header, 4)[0]
        else:
            raise ValueError("FFmpeg binary is not a thin 64-bit Mach-O executable.")
        architectures = {0x01000007: "x86_64", 0x0100000C: "arm64"}
        if cpu_type not in architectures:
            raise ValueError("FFmpeg Mach-O architecture is unsupported.")
        return architectures[cpu_type]
    raise ValueError(f"Unsupported verification platform: {expected_platform}")


def _run(binary: Path, *arguments: str) -> str:
    completed = subprocess.run(
        [str(binary), *arguments],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return completed.stdout + completed.stderr


def _write_synthetic_wav(path: Path, duration_seconds: int = 3) -> None:
    sample_rate = 16_000
    frame_count = sample_rate * duration_seconds
    with wave.open(str(path), "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(sample_rate)
        for index in range(frame_count):
            sample = 6000 if (index // 40) % 2 == 0 else -6000
            target.writeframesraw(struct.pack("<h", sample))


def run_mp3_smoke(binary: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="music-dna-ffmpeg-smoke-") as temporary:
        root = Path(temporary)
        source = root / "source.wav"
        encoded = root / "encoded.mp3"
        decoded = root / "decoded.wav"
        _write_synthetic_wav(source)
        _run(binary, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
             "-codec:a", "libmp3lame", "-b:a", "128k", str(encoded))
        if not encoded.is_file() or encoded.stat().st_size <= 0:
            raise ValueError("FFmpeg MP3 smoke test produced no output.")
        _run(binary, "-hide_banner", "-loglevel", "error", "-y", "-i", str(encoded), str(decoded))
        with wave.open(str(decoded), "rb") as result:
            duration = result.getnframes() / result.getframerate()
        if abs(duration - 3.0) > 0.25:
            raise ValueError("FFmpeg MP3 smoke test duration is invalid.")


def verify_binary(
    binary: Path,
    manifest_path: Path,
    platform_name: str,
    architecture: str,
    *,
    record_build: bool = False,
) -> dict[str, object]:
    if not binary.is_file():
        raise ValueError(f"FFmpeg binary is missing: {binary}")
    if os.name != "nt" and not os.access(binary, os.X_OK):
        raise ValueError("FFmpeg binary is not executable.")
    detected = detect_binary_architecture(binary, platform_name)
    if detected != architecture:
        raise ValueError(f"Expected {architecture} FFmpeg, found {detected}.")
    version_output = _run(binary, "-version")
    parse_version(version_output)
    buildconf_output = _run(binary, "-buildconf")
    flags = parse_buildconf(buildconf_output)
    encoder_output = _run(binary, "-hide_banner", "-encoders")
    if "libmp3lame" not in encoder_output:
        raise ValueError("FFmpeg libmp3lame encoder is unavailable.")
    run_mp3_smoke(binary)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    build_key = f"{platform_name}-{'x64' if platform_name == 'windows' else architecture}"
    entry = manifest.get("builds", {}).get(build_key)
    if not isinstance(entry, dict):
        raise ValueError(f"FFmpeg manifest entry is missing: {build_key}")
    binary_sha256 = sha256_file(binary)
    if record_build:
        entry.update(
            {
                "binary_sha256": binary_sha256,
                "configure_flags": flags,
                "build_environment": f"{platform.system()} {platform.release()} {architecture}",
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "status": "VERIFIED",
            }
        )
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    elif entry.get("binary_sha256") != binary_sha256 or entry.get("status") != "VERIFIED":
        raise ValueError("FFmpeg binary does not match a verified manifest entry.")
    return {
        "platform": platform_name,
        "architecture": detected,
        "ffmpeg_version": FFMPEG_VERSION,
        "lame_version": "3.100",
        "version_output": version_output.strip(),
        "buildconf_output": buildconf_output.strip(),
        "configure_flags": flags,
        "binary_sha256": binary_sha256,
        "gpl_enabled": False,
        "nonfree_enabled": False,
        "libmp3lame_available": True,
        "mp3_smoke": "PASS",
        "manifest_status": entry.get("status"),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--platform", choices=("macos", "windows"), required=True)
    parser.add_argument("--architecture", choices=("x86_64", "arm64"), required=True)
    parser.add_argument("--record-build", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    try:
        result = verify_binary(
            args.binary,
            args.manifest,
            args.platform,
            args.architecture,
            record_build=args.record_build,
        )
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error)) from None
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(
        f"Verified FFmpeg {FFMPEG_VERSION} {result['architecture']}: "
        f"{result['binary_sha256']}"
    )


if __name__ == "__main__":
    main()
