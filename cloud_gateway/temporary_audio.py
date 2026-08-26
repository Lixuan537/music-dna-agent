"""Validated temporary audio files with deterministic crash cleanup."""

from __future__ import annotations

import base64
import binascii
import hashlib
import time
import uuid
from pathlib import Path

from cloud_gateway.config import GatewayConfig
from cloud_gateway.schemas import AudioProviderInput
from cloud_gateway.storage import GatewayStorageError
from music_dna_agent.acoustic import analyze_audio_bytes

ALLOWED_AUDIO_TYPES = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".aac": "audio/aac",
    ".m4a": "audio/mp4",
    ".amr": "audio/amr",
    ".3gp": "audio/3gpp",
    ".3gpp": "audio/3gpp",
}

ALLOWED_MIME_TYPES = {
    ".wav": {"audio/wav", "audio/x-wav"},
    ".mp3": {"audio/mpeg"},
    ".aac": {"audio/aac", "audio/x-aac"},
    ".m4a": {"audio/mp4", "audio/x-m4a", "audio/mp4a-latm"},
    ".amr": {"audio/amr"},
    ".3gp": {"audio/3gpp", "video/3gpp"},
    ".3gpp": {"audio/3gpp", "video/3gpp"},
}


def _signature_matches(suffix: str, data: bytes) -> bool:
    if suffix == ".wav":
        return data.startswith(b"RIFF") and data[8:12] == b"WAVE"
    if suffix == ".mp3":
        return data.startswith(b"ID3") or (len(data) > 1 and data[0] == 0xFF)
    if suffix in {".m4a", ".3gp", ".3gpp"}:
        return len(data) > 12 and data[4:8] == b"ftyp"
    if suffix == ".amr":
        return data.startswith(b"#!AMR")
    if suffix == ".aac":
        return len(data) > 1 and data[0] == 0xFF
    return False


class TemporaryAudioStore:
    def __init__(self, config: GatewayConfig) -> None:
        self.config = config
        self.directory = config.temporary_audio_directory or (
            config.database_path.parent / "temporary_audio"
        )
        self.directory.mkdir(parents=True, exist_ok=True)

    def cleanup_stale(self, now: float | None = None) -> int:
        cutoff = (now or time.time()) - self.config.temporary_file_ttl_seconds
        removed = 0
        for path in self.directory.glob("music-dna-*.*"):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink(missing_ok=True)
                    removed += 1
            except OSError:
                continue
        return removed

    def create(
        self,
        *,
        audio_base64: str,
        file_name: str,
        mime_type: str,
        expected_hash: str,
        reference_lyrics: str = "",
    ) -> AudioProviderInput:
        suffix = Path(file_name).suffix.lower()
        allowed_mimes = ALLOWED_MIME_TYPES.get(suffix)
        if not allowed_mimes:
            raise GatewayStorageError(
                "UNSUPPORTED_AUDIO_FORMAT", "Audio format is not supported for cloud analysis."
            )
        if mime_type.lower() not in allowed_mimes:
            raise GatewayStorageError(
                "INVALID_AUDIO", "Audio MIME type does not match the file extension."
            )
        try:
            data = base64.b64decode(audio_base64, validate=True)
        except (binascii.Error, ValueError):
            raise GatewayStorageError(
                "INVALID_AUDIO", "Audio upload encoding is invalid."
            ) from None
        if not data:
            raise GatewayStorageError("MISSING_AUDIO", "Audio upload is empty.")
        if len(data) > self.config.max_audio_size_bytes:
            raise GatewayStorageError(
                "AUDIO_TOO_LARGE",
                "Audio file exceeds the configured cloud analysis size limit.",
            )
        if hashlib.sha256(data).hexdigest() != expected_hash:
            raise GatewayStorageError("INVALID_AUDIO", "Audio hash verification failed.")
        if not _signature_matches(suffix, data):
            raise GatewayStorageError(
                "INVALID_AUDIO", "Audio content does not match its file type."
            )
        path = self.directory / f"music-dna-{uuid.uuid4().hex}{suffix}"
        try:
            path.write_bytes(data)
            _, features = analyze_audio_bytes(data, file_name)
            if features.duration_seconds > self.config.max_audio_duration_seconds:
                raise GatewayStorageError(
                    "AUDIO_TOO_LONG",
                    "Audio duration exceeds the configured cloud analysis limit.",
                )
            return AudioProviderInput(
                audio_hash=expected_hash,
                duration_seconds=features.duration_seconds,
                file_path=path,
                file_name=file_name,
                mime_type=mime_type,
                reference_lyrics=reference_lyrics,
                local_estimated_bpm=features.estimated_bpm,
            )
        except GatewayStorageError:
            path.unlink(missing_ok=True)
            raise
        except Exception:
            path.unlink(missing_ok=True)
            raise GatewayStorageError(
                "INVALID_AUDIO", "Audio content could not be decoded safely."
            ) from None
