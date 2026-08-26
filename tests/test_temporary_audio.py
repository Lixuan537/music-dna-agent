"""Temporary audio validation and deletion tests."""

import base64
import hashlib
import os
import time
import wave
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloud_gateway.app import create_app
from cloud_gateway.config import GatewayConfig
from cloud_gateway.providers import BailianAudioError, FakeAudioUnderstandingProvider
from cloud_gateway.schemas import AudioProviderInput
from cloud_gateway.storage import GatewayStorageError
from cloud_gateway.temporary_audio import TemporaryAudioStore


def _wav_bytes(seconds: int = 1) -> bytes:
    output = BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16_000)
        audio.writeframes(b"\x00\x00" * 16_000 * seconds)
    return output.getvalue()


def _store(tmp_path: Path) -> TemporaryAudioStore:
    return TemporaryAudioStore(
        GatewayConfig(
            database_path=tmp_path / "gateway.sqlite3",
            invite_code="fake-invite",
            temporary_audio_directory=tmp_path / "temporary",
        )
    )


def test_valid_audio_creates_server_measured_temporary_file(tmp_path: Path) -> None:
    data = _wav_bytes()
    created = _store(tmp_path).create(
        audio_base64=base64.b64encode(data).decode(),
        file_name="song.wav",
        mime_type="audio/wav",
        expected_hash=hashlib.sha256(data).hexdigest(),
    )
    assert created.file_path and created.file_path.exists()
    assert created.duration_seconds == pytest.approx(1.0, abs=0.1)
    assert created.local_estimated_bpm is not None
    created.file_path.unlink()


@pytest.mark.parametrize(
    ("file_name", "mime_type", "data"),
    [
        ("song.exe", "application/octet-stream", b"invalid"),
        ("song.wav", "audio/mpeg", _wav_bytes()),
        ("song.wav", "audio/wav", b"not-wave"),
    ],
)
def test_invalid_extension_mime_or_content_is_rejected_without_residue(
    tmp_path: Path, file_name: str, mime_type: str, data: bytes
) -> None:
    store = _store(tmp_path)
    with pytest.raises(GatewayStorageError):
        store.create(
            audio_base64=base64.b64encode(data).decode(),
            file_name=file_name,
            mime_type=mime_type,
            expected_hash=hashlib.sha256(data).hexdigest(),
        )
    assert not list(store.directory.glob("music-dna-*"))


@pytest.mark.parametrize(
    ("file_name", "mime_type"),
    [
        ("song.wav", "audio/x-wav"),
        ("song.aac", "audio/x-aac"),
        ("song.m4a", "audio/x-m4a"),
        ("song.3gp", "video/3gpp"),
    ],
)
def test_safe_platform_mime_aliases_reach_content_validation(
    tmp_path: Path, file_name: str, mime_type: str
) -> None:
    with pytest.raises(GatewayStorageError) as caught:
        _store(tmp_path).create(
            audio_base64=base64.b64encode(b"not-valid-audio").decode(),
            file_name=file_name,
            mime_type=mime_type,
            expected_hash=hashlib.sha256(b"not-valid-audio").hexdigest(),
        )
    assert caught.value.code == "INVALID_AUDIO"


@pytest.mark.parametrize(
    ("kwargs", "expected_code"),
    [
        ({"audio_base64": "%%%"}, "INVALID_AUDIO"),
        ({"audio_base64": ""}, "MISSING_AUDIO"),
        ({"expected_hash": "0" * 64}, "INVALID_AUDIO"),
        ({"file_name": "song.flac", "mime_type": "audio/flac"}, "UNSUPPORTED_AUDIO_FORMAT"),
    ],
)
def test_audio_validation_returns_specific_safe_codes(
    tmp_path: Path, kwargs: dict[str, str], expected_code: str
) -> None:
    data = _wav_bytes()
    values = {
        "audio_base64": base64.b64encode(data).decode(),
        "file_name": "song.wav",
        "mime_type": "audio/wav",
        "expected_hash": hashlib.sha256(data).hexdigest(),
    }
    values.update(kwargs)
    with pytest.raises(GatewayStorageError) as caught:
        _store(tmp_path).create(**values)
    assert caught.value.code == expected_code


def test_stale_cleanup_only_removes_expired_gateway_audio(tmp_path: Path) -> None:
    store = _store(tmp_path)
    stale = store.directory / "music-dna-stale.wav"
    recent = store.directory / "music-dna-recent.wav"
    unrelated = store.directory / "other.wav"
    for path in (stale, recent, unrelated):
        path.write_bytes(b"fixture")
    old = time.time() - store.config.temporary_file_ttl_seconds - 10
    os.utime(stale, (old, old))

    assert store.cleanup_stale() == 1
    assert not stale.exists()
    assert recent.exists()
    assert unrelated.exists()


def _register(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/v1/installations/register",
        json={
            "installation_uuid": "be0ee1f0-fd17-4c54-9250-b135b80fbb1f",
            "invite_code": "fake-invite",
        },
    )
    return {"Authorization": f"Bearer {response.json()['token']}"}


def _upload_payload(data: bytes, request_id: str) -> dict[str, object]:
    return {
        "request_id": request_id,
        "audio_hash": hashlib.sha256(data).hexdigest(),
        "file_size_bytes": len(data),
        "file_name": "song.wav",
        "mime_type": "audio/wav",
        "audio_base64": base64.b64encode(data).decode(),
    }


def test_gateway_success_deletes_temporary_audio_and_consumes_one_quota(
    tmp_path: Path,
) -> None:
    config = GatewayConfig(
        database_path=tmp_path / "gateway.sqlite3",
        invite_code="fake-invite",
        audio_provider="bailian",
        temporary_audio_directory=tmp_path / "temporary",
    )
    provider = FakeAudioUnderstandingProvider()
    app = create_app(config, audio_provider=provider)
    client = TestClient(app)
    headers = _register(client)
    response = client.post(
        "/v1/analysis-jobs",
        headers=headers,
        json=_upload_payload(_wav_bytes(), "real-job-1"),
    )
    job = client.get(f"/v1/analysis-jobs/{response.json()['id']}", headers=headers).json()
    assert job["status"] == "completed"
    assert job["result"]["lyric_versions"] == []
    assert job["usage"]["model"] == "fake-audio-v1"
    assert not list((tmp_path / "temporary").glob("music-dna-*"))
    assert client.get("/v1/quota", headers=headers).json()["used"] == 1
    retry = client.post(
        "/v1/analysis-jobs",
        headers=headers,
        json=_upload_payload(_wav_bytes(), "real-job-1"),
    )
    assert retry.json()["id"] == response.json()["id"]
    assert provider.call_count == 1
    assert client.get("/v1/quota", headers=headers).json()["used"] == 1


class FailingProvider(FakeAudioUnderstandingProvider):
    def analyze(self, provider_input: AudioProviderInput):
        raise BailianAudioError("AI_RESPONSE_INVALID")


def test_gateway_provider_failure_deletes_audio_and_releases_quota(tmp_path: Path) -> None:
    config = GatewayConfig(
        database_path=tmp_path / "gateway.sqlite3",
        invite_code="fake-invite",
        audio_provider="bailian",
        temporary_audio_directory=tmp_path / "temporary",
    )
    app = create_app(config, audio_provider=FailingProvider())
    client = TestClient(app)
    headers = _register(client)
    response = client.post(
        "/v1/analysis-jobs",
        headers=headers,
        json=_upload_payload(_wav_bytes(), "real-job-2"),
    )
    job = client.get(f"/v1/analysis-jobs/{response.json()['id']}", headers=headers).json()
    assert job["status"] == "failed"
    assert job["error_type"] == "AI_RESPONSE_INVALID"
    assert not list((tmp_path / "temporary").glob("music-dna-*"))
    quota = client.get("/v1/quota", headers=headers).json()
    assert quota["used"] == quota["reserved"] == 0
