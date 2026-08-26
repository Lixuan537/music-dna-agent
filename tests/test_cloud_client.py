"""Desktop cloud client and anonymous identity tests without network access."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from cloud_gateway.app import create_app
from cloud_gateway.config import GatewayConfig
from music_dna_agent.audio_preparation import PreparedAudio
from music_dna_agent.cloud_client import (
    CLOUD_AUDIO_UPLOAD_TIMEOUT_SECONDS,
    CLOUD_HTTP_TIMEOUT_SECONDS,
    CLOUD_JOB_FOREGROUND_WAIT_SECONDS,
    CLOUD_JOB_POLL_INTERVAL_SECONDS,
    CloudClient,
    CloudGatewayError,
    canonical_audio_mime_type,
)
from music_dna_agent.cloud_models import AnalysisJob
from music_dna_agent.installation_identity import (
    InstallationIdentity,
    InstallationIdentityStore,
    normalize_gateway_url,
)


class LocalGatewayTransport:
    def __init__(self, app) -> None:
        self.client = TestClient(app)
        self.calls: list[tuple[str, str]] = []
        self.json_payloads: list[dict[str, object]] = []
        self.request_kwargs: list[dict[str, object]] = []

    def request(self, method: str, url: str, **kwargs) -> httpx.Response:
        self.calls.append((method, url))
        self.request_kwargs.append(kwargs)
        if isinstance(kwargs.get("json"), dict):
            self.json_payloads.append(kwargs["json"])
        path = url.removeprefix("http://gateway.test")
        test_kwargs = dict(kwargs)
        test_kwargs.pop("timeout", None)
        return self.client.request(method, path, **test_kwargs)


def test_client_registers_persists_identity_and_runs_fake_job(tmp_path: Path) -> None:
    app = create_app(GatewayConfig(tmp_path / "gateway.sqlite3", "fake-invite"))
    transport = LocalGatewayTransport(app)
    identity_path = tmp_path / "identity.json"
    client = CloudClient(
        "http://gateway.test",
        InstallationIdentityStore(identity_path),
        transport=transport,
    )

    identity = client.register("fake-invite")
    assert identity.token
    assert identity.gateway_url == "http://gateway.test"
    assert "token" not in repr(identity).lower()
    assert InstallationIdentityStore(identity_path).load_or_create().token == identity.token
    persisted = json.loads(identity_path.read_text(encoding="utf-8"))
    assert "installation_token" in persisted
    assert "token" not in persisted
    assert "invite_code" not in persisted
    assert client.get_quota().remaining == 15
    assert client.get_capabilities().is_fake is True

    job = client.create_analysis_job(
        prepared_audio=PreparedAudio.direct(
            b"local fake audio", "audio.mp3", duration_seconds=None
        ),
        request_id="desktop-request-1",
    )
    assert job.status == "pending"
    completed = client.poll_job(job.id)
    assert completed.status == "completed"
    assert completed.result and completed.result.is_fake
    assert client.get_quota().remaining == 14
    assert all(url.startswith("http://gateway.test/") for _, url in transport.calls)
    assert completed.id == job.id
    analysis_call = next(
        kwargs
        for (method, url), kwargs in zip(transport.calls, transport.request_kwargs)
        if method == "POST" and url.endswith("/v1/analysis-jobs")
    )
    assert analysis_call["timeout"] == CLOUD_AUDIO_UPLOAD_TIMEOUT_SECONDS


def test_legacy_identity_preserves_uuid_but_drops_unbound_registration(tmp_path: Path) -> None:
    path = tmp_path / "identity.json"
    store = InstallationIdentityStore(path)
    store.save(InstallationIdentity("stable-uuid", "legacy-id", "legacy-token"))

    identity = store.load_for_gateway("https://api.musicdnaai.com")

    assert identity.installation_uuid == "stable-uuid"
    assert identity.installation_id == ""
    assert identity.token == ""
    assert identity.gateway_url == "https://api.musicdnaai.com"
    assert path.stat().st_mode & 0o777 == 0o600


def test_identity_from_local_gateway_is_not_sent_to_production(tmp_path: Path) -> None:
    path = tmp_path / "identity.json"
    store = InstallationIdentityStore(path)
    store.save(
        InstallationIdentity(
            "stable-uuid", "local-id", "local-token", "http://127.0.0.1:8765"
        )
    )
    transport = LocalGatewayTransport(
        create_app(GatewayConfig(tmp_path / "gateway.sqlite3", "fake-invite"))
    )
    client = CloudClient("https://api.musicdnaai.com/", store, transport=transport)

    with pytest.raises(CloudGatewayError) as caught:
        client.get_capabilities()

    assert getattr(caught.value, "code", "") == "UNAUTHORIZED_INSTALLATION"
    assert transport.calls == []
    assert store.load_or_create().installation_uuid == "stable-uuid"
    assert store.load_or_create().token == ""


def test_identity_for_current_gateway_reuses_token_with_normalized_url(tmp_path: Path) -> None:
    path = tmp_path / "identity.json"
    store = InstallationIdentityStore(path)
    store.save(
        InstallationIdentity(
            "stable-uuid",
            "production-id",
            "opaque-token",
            "https://api.musicdnaai.com/",
        )
    )
    client = CloudClient("https://api.musicdnaai.com", store, transport=None)

    identity = client.identity()

    assert identity.installation_id == "production-id"
    assert identity.token == "opaque-token"
    assert identity.gateway_url == "https://api.musicdnaai.com"
    assert normalize_gateway_url("https://api.musicdnaai.com/") == client.base_url


def test_client_creates_and_recovers_independent_lyric_generation(tmp_path: Path) -> None:
    app = create_app(GatewayConfig(tmp_path / "gateway.sqlite3", "fake-invite"))
    transport = LocalGatewayTransport(app)
    client = CloudClient(
        "http://gateway.test",
        InstallationIdentityStore(tmp_path / "identity.json"),
        transport=transport,
    )
    client.register("fake-invite")
    job = client.create_analysis_job(
        prepared_audio=PreparedAudio.direct(
            b"local fake audio", "audio.mp3", duration_seconds=180
        ),
        request_id="desktop-audio-request",
    )
    completed_job = client.poll_job(job.id)

    generation = client.create_lyric_generation(
        completed_job.id,
        request_id="desktop-lyrics-request",
        reference_lyrics="参考歌词只用于当次生成",
        theme="欢迎老朋友回家",
        language="zh",
    )
    completed = client.poll_lyric_generation(generation.id)
    recovered = client.get_latest_lyric_generation(completed_job.id)

    assert completed.status == "completed"
    assert completed.result and len(completed.result.lyrics) == 5
    assert recovered.id == completed.id
    assert app.state.audio_provider.call_count == 1
    assert app.state.text_provider.call_count == 1
    assert "audio_base64" not in transport.json_payloads[-1]


def test_client_sends_hash_and_metadata_not_audio_bytes(tmp_path: Path) -> None:
    app = create_app(GatewayConfig(tmp_path / "gateway.sqlite3", "fake-invite"))
    transport = LocalGatewayTransport(app)
    client = CloudClient(
        "http://gateway.test",
        InstallationIdentityStore(tmp_path / "identity.json"),
        transport=transport,
    )
    client.register("fake-invite")
    audio = b"private audio bytes"
    client.create_analysis_job(
        prepared_audio=PreparedAudio.direct(audio, "audio.mp3", duration_seconds=None),
        request_id="desktop-request-2",
    )

    assert audio.decode() not in str(transport.calls)
    assert not any("api_key" in url.lower() for _, url in transport.calls)


def test_client_uses_platform_independent_canonical_audio_mimes() -> None:
    assert canonical_audio_mime_type("song.wav") == "audio/wav"
    assert canonical_audio_mime_type("song.AAC") == "audio/aac"
    assert canonical_audio_mime_type("song.m4a") == "audio/mp4"
    assert canonical_audio_mime_type("song.3gp") == "audio/3gpp"
    assert canonical_audio_mime_type("song.flac") is None


def test_client_uploads_only_prepared_bytes_not_original_large_audio(tmp_path: Path) -> None:
    app = create_app(GatewayConfig(tmp_path / "gateway.sqlite3", "fake-invite"))
    transport = LocalGatewayTransport(app)
    client = CloudClient(
        "http://gateway.test",
        InstallationIdentityStore(tmp_path / "identity.json"),
        transport=transport,
    )
    client.register("fake-invite")
    original = b"original-private-audio" * 100
    optimized = b"ID3-optimized-copy"
    prepared = PreparedAudio(
        original_name="song.wav",
        original_size_bytes=len(original),
        original_format="wav",
        audio_bytes=optimized,
        prepared_name="song-ai-analysis.mp3",
        prepared_size_bytes=len(optimized),
        prepared_format="mp3",
        sha256=hashlib.sha256(optimized).hexdigest(),
        bitrate_kbps=128,
        duration_seconds=180,
        was_transcoded=True,
        reason="too_large",
    )

    source_hash = hashlib.sha256(original).hexdigest()
    created = client.create_analysis_job(
        prepared_audio=prepared,
        request_id="prepared-request-1",
        source_audio_hash=source_hash,
    )

    payload = transport.json_payloads[-1]
    assert base64.b64decode(str(payload["audio_base64"])) == optimized
    assert base64.b64encode(original).decode() not in str(payload)
    assert payload["file_size_bytes"] == len(optimized)
    assert payload["source_audio_hash"] == source_hash
    assert payload["prepared_audio_hash"] == hashlib.sha256(optimized).hexdigest()
    assert payload["source_audio_hash"] != payload["prepared_audio_hash"]

    recovered = client.find_job_by_source_hash(source_hash)
    assert recovered.id == created.id
    assert recovered.source_audio_hash == source_hash
    assert recovered.prepared_audio_hash == prepared.sha256
    assert source_hash not in str(transport.calls)


class _FakeClock:
    def __init__(self) -> None:
        self.value = 0.0

    def monotonic(self) -> float:
        return self.value

    def sleep(self, seconds: float) -> None:
        self.value += seconds


@pytest.mark.parametrize("completion_seconds", [5, 35, 55, 90])
def test_poll_job_allows_long_jobs_without_old_30_second_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, completion_seconds: int
) -> None:
    client = CloudClient(
        "http://gateway.test",
        InstallationIdentityStore(tmp_path / "identity.json"),
        transport=LocalGatewayTransport(
            create_app(GatewayConfig(tmp_path / "gateway.sqlite3", "fake-invite"))
        ),
    )
    clock = _FakeClock()
    statuses: list[str] = []

    def fake_get_job(_job_id: str) -> AnalysisJob:
        status = "completed" if clock.value >= completion_seconds else "running"
        statuses.append(status)
        return _analysis_job(status)

    monkeypatch.setattr(client, "get_job", fake_get_job)
    job = client.poll_job(
        "long-job",
        poll_interval=5,
        foreground_wait_seconds=120,
        monotonic=clock.monotonic,
        sleep=clock.sleep,
    )

    assert job.status == "completed"
    assert statuses[-1] == "completed"


def test_poll_job_returns_still_running_at_foreground_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = CloudClient(
        "http://gateway.test",
        InstallationIdentityStore(tmp_path / "identity.json"),
        transport=LocalGatewayTransport(
            create_app(GatewayConfig(tmp_path / "gateway.sqlite3", "fake-invite"))
        ),
    )
    clock = _FakeClock()
    monkeypatch.setattr(client, "get_job", lambda _job_id: _analysis_job("running"))

    job = client.poll_job(
        "slow-job",
        poll_interval=3,
        foreground_wait_seconds=9,
        monotonic=clock.monotonic,
        sleep=clock.sleep,
    )

    assert job.status == "running"
    assert clock.value == 9


def test_cloud_timing_defaults_are_separate_and_reasonable() -> None:
    assert 5 <= CLOUD_HTTP_TIMEOUT_SECONDS <= 15
    assert 60 <= CLOUD_AUDIO_UPLOAD_TIMEOUT_SECONDS <= 180
    assert 2 <= CLOUD_JOB_POLL_INTERVAL_SECONDS <= 3
    assert 120 <= CLOUD_JOB_FOREGROUND_WAIT_SECONDS <= 180


def _analysis_job(status: str) -> AnalysisJob:
    from datetime import datetime

    now = datetime.now().astimezone()
    return AnalysisJob(
        id="long-job",
        installation_id="installation-id",
        request_id="request-id",
        audio_hash="0" * 64,
        status=status,
        current_step=status,
        file_size_bytes=1,
        provider="fake",
        created_at=now,
        started_at=now,
        completed_at=now if status == "completed" else None,
        pipeline_version="test-v1",
    )
