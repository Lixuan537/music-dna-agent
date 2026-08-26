"""Mocked Bailian audio provider tests; no test may access the network."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from cloud_gateway.providers import (
    BailianAudioConfig,
    BailianAudioError,
    BailianAudioUnderstandingProvider,
    FakeAudioUnderstandingProvider,
)
from cloud_gateway.schemas import AudioProviderInput


class FakeCompletions:
    def __init__(self, text: str = "", error: Exception | None = None) -> None:
        self.text = text
        self.error = error
        self.call_count = 0
        self.kwargs = None

    def create(self, **kwargs):
        self.call_count += 1
        self.kwargs = kwargs
        if self.error:
            raise self.error
        midpoint = max(1, len(self.text) // 2)
        usage = SimpleNamespace(prompt_tokens=120, completion_tokens=80, total_tokens=200)
        return iter(
            [
                SimpleNamespace(
                    id="request-safe-id",
                    choices=[SimpleNamespace(delta=SimpleNamespace(content=self.text[:midpoint]))],
                    usage=None,
                ),
                SimpleNamespace(
                    id="request-safe-id",
                    choices=[SimpleNamespace(delta=SimpleNamespace(content=self.text[midpoint:]))],
                    usage=usage,
                ),
            ]
        )


class FakeOpenAIClient:
    def __init__(self, completions: FakeCompletions) -> None:
        self.chat = SimpleNamespace(completions=completions)


def _valid_json() -> str:
    fixture = FakeAudioUnderstandingProvider().analyze(
        AudioProviderInput(audio_hash="0" * 64, duration_seconds=180)
    )
    return json.dumps(
        {
            "music_dna": fixture.music_dna.model_dump(),
            "lyric_dna": fixture.lyric_dna.model_dump(),
        },
        ensure_ascii=False,
    )


def _provider(tmp_path: Path, completions: FakeCompletions):
    path = tmp_path / "song.mp3"
    path.write_bytes(b"ID3-real-audio-fixture")
    config = BailianAudioConfig(
        api_key="server-only-secret",
        base_url="https://workspace.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
    )
    provider = BailianAudioUnderstandingProvider(config, client=FakeOpenAIClient(completions))
    provider_input = AudioProviderInput(
        audio_hash="0" * 64,
        duration_seconds=180,
        file_path=path,
        file_name="song.mp3",
        mime_type="audio/mpeg",
        reference_lyrics="准确歌词仅用于结构分析",
        local_estimated_bpm=82,
    )
    return provider, provider_input, config


def test_bailian_builds_one_streaming_audio_request_and_normalizes_usage(tmp_path: Path) -> None:
    completions = FakeCompletions(f"```json\n{_valid_json()}\n```")
    provider, provider_input, config = _provider(tmp_path, completions)

    result = provider.analyze(provider_input)

    assert completions.call_count == 1
    request = completions.kwargs
    assert request["model"] == "qwen3.5-omni-plus"
    assert request["stream"] is True
    assert request["stream_options"] == {"include_usage": True}
    content = request["messages"][0]["content"]
    assert content[0]["type"] == "input_audio"
    assert content[0]["input_audio"]["data"].startswith("data:audio/mpeg;base64,")
    assert "准确歌词仅用于结构分析" in content[1]["text"]
    assert config.api_key not in json.dumps(request, ensure_ascii=False)
    assert result.music_dna.provider == "aliyun_bailian"
    assert result.music_dna.is_fake is False
    assert result.music_dna.atmosphere.value
    assert result.music_dna.hook.value
    assert result.usage.input_tokens == 120
    assert result.usage.output_tokens == 80
    assert result.usage.total_tokens == 200
    assert result.usage.request_id == "request-safe-id"
    assert result.usage.estimated_cost is None


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ("not-json", "AI_RESPONSE_INVALID"),
        ('{"music_dna": {}}', "AI_RESPONSE_INVALID"),
        ("", "AI_RESPONSE_INVALID"),
    ],
)
def test_malformed_or_incomplete_response_fails_once_safely(
    tmp_path: Path, response: str, expected: str
) -> None:
    completions = FakeCompletions(response)
    provider, provider_input, config = _provider(tmp_path, completions)
    with pytest.raises(BailianAudioError) as caught:
        provider.analyze(provider_input)
    assert caught.value.error_type == expected
    assert completions.call_count == 1
    assert config.api_key not in str(caught.value)
    assert config.api_key not in repr(caught.value)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (type("TimeoutException", (Exception,), {})("server-only-secret"), "AI_TIMEOUT"),
        (
            type("AuthenticationError", (Exception,), {})("server-only-secret"),
            "AI_AUTHENTICATION_FAILED",
        ),
        (RuntimeError("server-only-secret"), "AI_PROVIDER_FAILED"),
    ],
)
def test_provider_errors_are_sanitized_without_secret_or_retry(
    tmp_path: Path, error: Exception, expected: str
) -> None:
    completions = FakeCompletions(error=error)
    provider, provider_input, config = _provider(tmp_path, completions)
    with pytest.raises(BailianAudioError) as caught:
        provider.analyze(provider_input)
    assert caught.value.error_type == expected
    assert completions.call_count == 1
    assert config.api_key not in str(caught.value)
    assert config.api_key not in repr(config)


def test_bailian_config_rejects_non_beijing_or_unsupported_model() -> None:
    with pytest.raises(ValueError):
        BailianAudioConfig("secret", "https://example.com/compatible-mode/v1").validate()
    with pytest.raises(ValueError):
        BailianAudioConfig(
            "secret",
            "https://workspace.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
            "qwen-audio-turbo",
        ).validate()
