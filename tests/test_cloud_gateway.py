"""Gateway contract, quota, idempotency and fake vertical-slice tests."""

from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloud_gateway.app import create_app
from cloud_gateway.config import GatewayConfig
from cloud_gateway.orchestrator import compile_suno_prompt
from cloud_gateway.providers import (
    FakeAudioUnderstandingProvider,
    FakeTextGenerationProvider,
)
from cloud_gateway.resolver import resolve_music_dna
from cloud_gateway.schemas import AudioProviderInput, DeepAnalysisResult, InferredValue


@pytest.fixture
def gateway(tmp_path: Path):
    audio = FakeAudioUnderstandingProvider()
    text = FakeTextGenerationProvider()
    app = create_app(
        GatewayConfig(database_path=tmp_path / "gateway.sqlite3", invite_code="fake-invite"),
        audio_provider=audio,
        text_provider=text,
    )
    return TestClient(app), app, audio, text


def _register(
    client: TestClient,
    *,
    invite: str = "fake-invite",
    installation_uuid: str = "10e3b0d8-67f3-4518-b4bf-0240ab8d2279",
) -> tuple[str, str]:
    response = client.post(
        "/v1/installations/register",
        json={"installation_uuid": installation_uuid, "invite_code": invite},
    )
    data = response.json()
    return data.get("installation_id", ""), data.get("token", "")


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _payload(index: int = 1, *, request_id: str | None = None) -> dict[str, object]:
    return {
        "request_id": request_id or f"request-{index:04d}",
        "source_audio_hash": f"{index + 1000:064x}",
        "prepared_audio_hash": f"{index:064x}",
        "audio_hash": f"{index:064x}",
        "file_size_bytes": 1024,
        "audio_duration_seconds": 180,
    }


def _stored_job(client: TestClient, token: str, job_id: str) -> dict[str, object]:
    response = client.get(f"/v1/analysis-jobs/{job_id}", headers=_headers(token))
    assert response.status_code == 200
    return response.json()


def test_public_health_check_does_not_require_installation_token(gateway) -> None:
    client, _, _, _ = gateway

    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_registration_requires_valid_invite_and_returns_opaque_token(gateway) -> None:
    client, _, _, _ = gateway
    invalid = client.post(
        "/v1/installations/register",
        json={"installation_uuid": "invalid-install", "invite_code": "wrong"},
    )
    assert invalid.status_code == 403
    assert invalid.json()["detail"]["code"] == "INVALID_INVITE"

    installation_id, token = _register(client)
    assert installation_id
    assert len(token) >= 32
    assert "fake-invite" not in token


def test_quota_starts_at_fifteen_and_success_consumes_one(gateway) -> None:
    client, _, _, _ = gateway
    _, token = _register(client)
    before = client.get("/v1/quota", headers=_headers(token)).json()
    assert before["limit"] == 15
    assert before["used"] == before["reserved"] == 0
    assert before["remaining"] == 15

    response = client.post("/v1/analysis-jobs", headers=_headers(token), json=_payload())
    assert response.status_code == 200
    assert response.json()["status"] == "pending"
    assert _stored_job(client, token, response.json()["id"])["status"] == "completed"
    after = client.get("/v1/quota", headers=_headers(token)).json()
    assert after["used"] == 1
    assert after["reserved"] == 0
    assert after["remaining"] == 14
    assert "+08:00" in after["reset_at"]


def test_fifteenth_completes_and_sixteenth_is_server_rejected(gateway) -> None:
    client, _, _, _ = gateway
    _, token = _register(client)
    for index in range(15):
        assert (
            client.post(
                "/v1/analysis-jobs", headers=_headers(token), json=_payload(index + 1)
            ).status_code
            == 200
        )
    rejected = client.post("/v1/analysis-jobs", headers=_headers(token), json=_payload(16))
    assert rejected.status_code == 429
    assert rejected.json()["detail"]["code"] == "DAILY_QUOTA_EXCEEDED"


def test_concurrent_requests_never_exceed_limit(gateway) -> None:
    client, _, _, _ = gateway
    _, token = _register(client)

    def submit(index: int) -> int:
        return client.post(
            "/v1/analysis-jobs", headers=_headers(token), json=_payload(index)
        ).status_code

    with ThreadPoolExecutor(max_workers=20) as pool:
        statuses = list(pool.map(submit, range(1, 21)))
    assert statuses.count(200) == 15
    assert statuses.count(429) == 5
    quota = client.get("/v1/quota", headers=_headers(token)).json()
    assert quota["used"] == 15
    assert quota["remaining"] == 0


def test_idempotent_retry_returns_same_job_without_provider_or_quota_duplication(gateway) -> None:
    client, _, audio, text = gateway
    _, token = _register(client)
    payload = _payload(request_id="same-request-id")
    first = client.post("/v1/analysis-jobs", headers=_headers(token), json=payload).json()
    second = client.post("/v1/analysis-jobs", headers=_headers(token), json=payload).json()
    assert first["id"] == second["id"]
    assert audio.call_count == 1
    assert text.call_count == 0
    assert client.get("/v1/quota", headers=_headers(token)).json()["used"] == 1


class FailingAudioProvider(FakeAudioUnderstandingProvider):
    def analyze(self, provider_input: AudioProviderInput):
        self.call_count += 1
        raise RuntimeError("provider secret must not surface")


class FailingTextProvider(FakeTextGenerationProvider):
    def generate_lyrics(self, generation_input):
        self.call_count += 1
        raise RuntimeError("provider secret must not surface")


def test_provider_failure_marks_job_failed_and_releases_reservation(tmp_path: Path) -> None:
    audio = FailingAudioProvider()
    text = FakeTextGenerationProvider()
    app = create_app(
        GatewayConfig(tmp_path / "failure.sqlite3", "fake-invite"),
        audio_provider=audio,
        text_provider=text,
    )
    client = TestClient(app)
    _, token = _register(client)
    response = client.post("/v1/analysis-jobs", headers=_headers(token), json=_payload())
    failed = _stored_job(client, token, response.json()["id"])
    assert failed["status"] == "failed"
    assert failed["result"] is None
    assert failed["error_type"] == "PROVIDER_FAILED"
    quota = client.get("/v1/quota", headers=_headers(token)).json()
    assert quota["used"] == quota["reserved"] == 0
    assert quota["remaining"] == 15


def test_fake_audio_job_returns_dna_without_implicitly_generating_lyrics(gateway) -> None:
    client, _, audio, text = gateway
    _, token = _register(client)
    created = client.post("/v1/analysis-jobs", headers=_headers(token), json=_payload()).json()
    data = _stored_job(client, token, created["id"])
    result = data["result"]
    assert data["status"] == "completed"
    assert data["provider"] == "fake"
    assert result["is_fake"] is True
    assert result["music_dna"]["is_fake"] is True
    assert result["music_dna"]["genre"]["evidence"]
    assert len(result["music_dna"]["sections"]) == 10
    assert result["lyric_versions"] == []
    assert audio.call_count == 1
    assert text.call_count == 0


def test_unknown_values_are_omitted_from_compiled_prompt(gateway) -> None:
    _, _, audio, _ = gateway
    provider_result = audio.analyze(AudioProviderInput(audio_hash="0" * 64, duration_seconds=None))
    dna = provider_result.music_dna
    dna.vocal = InferredValue(value=None, status="unknown", source="fake_fixture")
    prompt = compile_suno_prompt(resolve_music_dna(None, dna))
    assert "male-presenting" not in prompt
    assert "unknown" not in prompt.lower()
    assert "approximately 82 BPM" in prompt


def test_auth_and_file_validation_are_server_authoritative(gateway) -> None:
    client, _, _, _ = gateway
    assert client.get("/v1/quota").status_code == 401
    _, token = _register(client)
    forged = _payload()
    forged["remaining"] = 999
    assert client.post("/v1/analysis-jobs", headers=_headers(token), json=forged).status_code == 422
    too_large = _payload(2)
    too_large["file_size_bytes"] = 100 * 1024 * 1024
    response = client.post("/v1/analysis-jobs", headers=_headers(token), json=too_large)
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "AUDIO_TOO_LARGE"
    with sqlite3.connect(gateway[1].state.config.database_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM analysis_jobs").fetchone()[0] == 0
    quota = client.get("/v1/quota", headers=_headers(token)).json()
    assert quota["used"] == quota["reserved"] == 0
    assert gateway[2].call_count == 0


def test_declared_duration_over_limit_is_rejected_before_job_or_provider(gateway) -> None:
    client, app, audio, _ = gateway
    _, token = _register(client)
    payload = _payload()
    payload["audio_duration_seconds"] = app.state.config.max_audio_duration_seconds + 1

    response = client.post("/v1/analysis-jobs", headers=_headers(token), json=payload)

    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "AUDIO_TOO_LONG"
    assert audio.call_count == 0


def test_phase_one_result_json_remains_readable_after_schema_upgrade(gateway) -> None:
    _, _, audio, text = gateway
    provider_result = audio.analyze(AudioProviderInput(audio_hash="0" * 64, duration_seconds=180))
    dna = provider_result.music_dna.model_dump()
    dna.pop("atmosphere")
    dna.pop("hook")
    dna.pop("cultural_regional_influence")
    legacy = {
        "music_dna": dna,
        "lyric_dna": provider_result.lyric_dna.model_dump(),
        "suno_prompt": "legacy prompt",
        "lyric_versions": [],
        "is_fake": True,
    }
    parsed = DeepAnalysisResult.model_validate(legacy)
    assert parsed.music_dna.atmosphere.status == "unknown"
    assert parsed.music_dna.hook.status == "unknown"
    assert parsed.music_dna.cultural_regional_influence.status == "unknown"
    assert parsed.resolved_music_dna is None
    assert parsed.usage is None


def test_independent_lyric_generation_is_idempotent_and_does_not_change_audio_quota(
    gateway,
) -> None:
    client, _, audio, text = gateway
    _, token = _register(client)
    job = client.post("/v1/analysis-jobs", headers=_headers(token), json=_payload()).json()
    assert _stored_job(client, token, job["id"])["status"] == "completed"
    before = client.get("/v1/quota", headers=_headers(token)).json()
    request = {
        "request_id": "lyrics-request-0001",
        "reference_lyrics": "这是只用于结构分析的参考歌词",
        "theme": "热情迎客",
        "language": "zh",
    }
    first = client.post(
        f"/v1/analysis-jobs/{job['id']}/lyrics",
        headers=_headers(token),
        json=request,
    ).json()
    second = client.post(
        f"/v1/analysis-jobs/{job['id']}/lyrics",
        headers=_headers(token),
        json=request,
    ).json()
    assert first["id"] == second["id"]
    stored = client.get(
        f"/v1/lyric-generations/{first['id']}", headers=_headers(token)
    ).json()
    assert stored["status"] == "completed"
    assert len(stored["result"]["lyrics"]) == 5
    assert stored["usage"]["model"] == "fake-text-v2"
    assert text.call_count == 1
    assert audio.call_count == 1
    after = client.get("/v1/quota", headers=_headers(token)).json()
    assert (after["used"], after["remaining"]) == (before["used"], before["remaining"])


def test_lyric_generation_is_installation_isolated_and_reference_is_not_persisted(
    gateway,
) -> None:
    client, app, _, _ = gateway
    _, token_a = _register(client)
    _, token_b = _register(
        client, installation_uuid="30e3b0d8-67f3-4518-b4bf-0240ab8d2279"
    )
    job = client.post("/v1/analysis-jobs", headers=_headers(token_a), json=_payload()).json()
    reference = "只能临时使用不能保存的准确歌词"
    created = client.post(
        f"/v1/analysis-jobs/{job['id']}/lyrics",
        headers=_headers(token_a),
        json={
            "request_id": "lyrics-private-0001",
            "reference_lyrics": reference,
        },
    ).json()
    denied = client.get(
        f"/v1/lyric-generations/{created['id']}", headers=_headers(token_b)
    )
    assert denied.status_code == 404
    with sqlite3.connect(app.state.config.database_path) as connection:
        row = connection.execute(
            "SELECT input_fingerprint, result_json, usage_json "
            "FROM analysis_lyric_generations WHERE id=?",
            (created["id"],),
        ).fetchone()
    assert reference not in str(row)
    assert len(row[0]) == 64


def test_lyrics_require_completed_audio_job_and_never_reinvoke_audio_provider(
    gateway,
) -> None:
    client, app, audio, text = gateway
    _, token = _register(client)
    pending, _ = app.state.storage.create_reserved_job(
        app.state.storage.authenticate(token),
        request_id="pending-audio-job",
        audio_hash="8" * 64,
        file_size_bytes=1024,
        audio_duration_seconds=180,
    )
    response = client.post(
        f"/v1/analysis-jobs/{pending.id}/lyrics",
        headers=_headers(token),
        json={"request_id": "lyrics-too-early"},
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "ANALYSIS_NOT_COMPLETED"
    assert audio.call_count == text.call_count == 0


def test_latest_lyric_generation_recovers_after_gateway_restart(gateway) -> None:
    client, app, _, _ = gateway
    _, token = _register(client)
    job = client.post("/v1/analysis-jobs", headers=_headers(token), json=_payload()).json()
    generation = client.post(
        f"/v1/analysis-jobs/{job['id']}/lyrics",
        headers=_headers(token),
        json={"request_id": "lyrics-restart-0001"},
    ).json()
    restarted = TestClient(
        create_app(
            app.state.config,
            audio_provider=FakeAudioUnderstandingProvider(),
            text_provider=FakeTextGenerationProvider(),
        )
    )
    recovered = restarted.get(
        f"/v1/analysis-jobs/{job['id']}/lyrics/latest",
        headers=_headers(token),
    ).json()
    assert recovered["id"] == generation["id"]
    assert recovered["status"] == "completed"
    assert len(recovered["result"]["lyrics"]) == 5


def test_text_failure_is_persisted_without_damaging_completed_audio_job(
    tmp_path: Path,
) -> None:
    audio = FakeAudioUnderstandingProvider()
    text = FailingTextProvider()
    app = create_app(
        GatewayConfig(tmp_path / "text-failure.sqlite3", "fake-invite"),
        audio_provider=audio,
        text_provider=text,
    )
    client = TestClient(app)
    _, token = _register(client)
    job = client.post("/v1/analysis-jobs", headers=_headers(token), json=_payload()).json()
    assert _stored_job(client, token, job["id"])["status"] == "completed"

    generation = client.post(
        f"/v1/analysis-jobs/{job['id']}/lyrics",
        headers=_headers(token),
        json={"request_id": "lyrics-failure-0001"},
    ).json()
    failed = client.get(
        f"/v1/lyric-generations/{generation['id']}", headers=_headers(token)
    ).json()

    assert failed["status"] == "failed"
    assert failed["error_type"] == "TEXT_PROVIDER_FAILED"
    assert "provider secret" not in str(failed)
    assert _stored_job(client, token, job["id"])["status"] == "completed"
    assert audio.call_count == text.call_count == 1


def test_source_hash_lookup_is_scoped_to_installation_and_does_not_expose_id(
    gateway,
) -> None:
    client, _, _, _ = gateway
    _, token_a = _register(client)
    _, token_b = _register(
        client, installation_uuid="20e3b0d8-67f3-4518-b4bf-0240ab8d2279"
    )
    payload = _payload()
    created = client.post(
        "/v1/analysis-jobs", headers=_headers(token_a), json=payload
    ).json()
    source_hash = str(payload["source_audio_hash"])

    found = client.get(
        "/v1/analysis-jobs/by-source",
        headers={**_headers(token_a), "X-Music-DNA-Source-Hash": source_hash},
    )
    hidden = client.get(
        "/v1/analysis-jobs/by-source",
        headers={**_headers(token_b), "X-Music-DNA-Source-Hash": source_hash},
    )

    assert found.status_code == 200
    assert found.json()["id"] == created["id"]
    assert found.json()["status"] == "completed"
    assert found.json()["source_audio_hash"] == source_hash
    assert found.json()["prepared_audio_hash"] == payload["prepared_audio_hash"]
    assert "installation_id" not in found.json()
    assert hidden.status_code == 404
    assert hidden.json()["detail"]["code"] == "JOB_NOT_FOUND"


def test_source_lookup_prefers_running_then_recent_completed(gateway) -> None:
    client, app, _, _ = gateway
    installation_id, token = _register(client)
    source_hash = "c" * 64
    completed_payload = _payload(1, request_id="completed-request")
    completed_payload["source_audio_hash"] = source_hash
    completed = client.post(
        "/v1/analysis-jobs", headers=_headers(token), json=completed_payload
    ).json()
    running_payload = _payload(2, request_id="running-request")
    running_payload["source_audio_hash"] = source_hash
    running = client.post(
        "/v1/analysis-jobs", headers=_headers(token), json=running_payload
    ).json()
    with sqlite3.connect(app.state.config.database_path) as connection:
        connection.execute(
            "UPDATE analysis_jobs SET status='running', current_step='audio_understanding' "
            "WHERE id=? AND installation_id=?",
            (running["id"], installation_id),
        )
        connection.commit()

    found_running = client.get(
        "/v1/analysis-jobs/by-source",
        headers={**_headers(token), "X-Music-DNA-Source-Hash": source_hash},
    ).json()
    assert found_running["id"] == running["id"]

    with sqlite3.connect(app.state.config.database_path) as connection:
        connection.execute(
            "UPDATE analysis_jobs SET status='completed', current_step='completed' WHERE id=?",
            (running["id"],),
        )
        connection.commit()
    found_completed = client.get(
        "/v1/analysis-jobs/by-source",
        headers={**_headers(token), "X-Music-DNA-Source-Hash": source_hash},
    ).json()
    assert found_completed["id"] == running["id"]
    assert found_completed["id"] != completed["id"]
