"""Mocked Bailian text provider tests; no test may access the network."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from cloud_gateway.providers import (
    BailianTextConfig,
    BailianTextError,
    BailianTextGenerationProvider,
    FakeAudioUnderstandingProvider,
    FakeTextGenerationProvider,
)
from cloud_gateway.resolver import resolve_music_dna
from cloud_gateway.schemas import AudioProviderInput, LyricGenerationInput


class FakeCompletions:
    def __init__(
        self,
        text: str = "",
        *,
        error: Exception | None = None,
        usage: object | None = None,
    ) -> None:
        self.text = text
        self.error = error
        self.usage = usage
        self.call_count = 0
        self.kwargs = None

    def create(self, **kwargs):
        self.call_count += 1
        self.kwargs = kwargs
        if self.error:
            raise self.error
        return SimpleNamespace(
            id="safe-text-request-id",
            choices=[SimpleNamespace(message=SimpleNamespace(content=self.text))],
            usage=self.usage,
        )


class FakeOpenAIClient:
    def __init__(self, completions: FakeCompletions) -> None:
        self.chat = SimpleNamespace(completions=completions)


def _generation_input(
    structure: list[str] | None = None,
    *,
    reference_lyrics: str = "",
) -> LyricGenerationInput:
    audio = FakeAudioUnderstandingProvider().analyze(
        AudioProviderInput(audio_hash="0" * 64, duration_seconds=180)
    )
    target = structure or ["Verse 1", "Chorus", "Instrumental", "Outro"]
    return LyricGenerationInput(
        music_dna=audio.music_dna,
        resolved_music_dna=resolve_music_dna(82, audio.music_dna),
        lyric_dna=audio.lyric_dna,
        professional_prompt="Concise professional Suno prompt",
        target_structure=target,
        reference_lyrics=reference_lyrics,
        theme="老朋友重逢",
        language="zh",
    )


def _valid_payload(generation_input: LyricGenerationInput) -> dict[str, object]:
    generated = FakeTextGenerationProvider().generate_lyrics(generation_input)
    return {"lyrics": [version.model_dump() for version in generated.lyrics]}


def _provider(completions: FakeCompletions):
    config = BailianTextConfig(
        api_key="server-only-text-secret",
        base_url="https://workspace.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
    )
    return (
        BailianTextGenerationProvider(config, client=FakeOpenAIClient(completions)),
        config,
    )


def test_bailian_text_builds_one_structured_request_with_compact_context() -> None:
    generation_input = _generation_input(
        ["Verse 1", "Chorus", "Post-Chorus", "Instrumental", "Outro"],
        reference_lyrics=(
            "[Verse 1]\n开门听见你说好久不见\n桌上的茶还热着\n"
            "[Chorus]\n今晚先别说再见\n坐下来把这杯喝完"
        ),
    )
    completions = FakeCompletions(
        json.dumps(_valid_payload(generation_input), ensure_ascii=False),
        usage=SimpleNamespace(prompt_tokens=900, completion_tokens=1800, total_tokens=2700),
    )
    provider, config = _provider(completions)

    result = provider.generate_lyrics(generation_input)

    assert completions.call_count == 1
    request = completions.kwargs
    assert request["model"] == "qwen3.7-plus"
    assert request["response_format"]["type"] == "json_schema"
    assert request["response_format"]["json_schema"]["strict"] is True
    assert request["extra_body"] == {"enable_thinking": False}
    prompt = json.dumps(request["messages"], ensure_ascii=False)
    assert "REFERENCE LYRICS — ANALYSIS ONLY" in prompt
    assert "do not rewrite" in prompt.lower()
    assert "reference_structure" in prompt
    assert "rhyme_parallelism" in prompt
    assert "natural_anti_ai" in prompt
    assert "hook_focus" in prompt
    assert "artistic" in prompt
    assert "Post-Chorus" in prompt
    assert '"approximate_line_count": 2' in request["messages"][1]["content"]
    assert "audio_base64" not in prompt
    assert "input_audio" not in prompt
    assert config.api_key not in prompt
    assert len(result.lyrics) == 5
    assert result.usage.input_tokens == 900
    assert result.usage.output_tokens == 1800
    assert result.usage.total_tokens == 2700
    assert result.usage.request_id == "safe-text-request-id"
    assert result.usage.provider == "aliyun_bailian"
    assert result.usage.estimated_cost is None


def test_config_uses_server_secret_and_rejects_audio_or_untrusted_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = {}

    def fake_openai(**kwargs):
        captured.update(kwargs)
        return FakeOpenAIClient(FakeCompletions())

    monkeypatch.setattr("cloud_gateway.providers.bailian_text.OpenAI", fake_openai)
    config = BailianTextConfig(
        "server-only-text-secret",
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
    )
    BailianTextGenerationProvider(config)
    assert captured["api_key"] == "server-only-text-secret"
    assert "server-only-text-secret" not in repr(config)
    with pytest.raises(ValueError):
        BailianTextConfig("secret", "https://example.com/compatible-mode/v1").validate()
    with pytest.raises(ValueError):
        BailianTextConfig(
            "secret",
            "https://workspace.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
            "qwen3.5-omni-plus",
        ).validate()


def test_server_configured_text_model_is_used_without_desktop_override() -> None:
    generation_input = _generation_input()
    completions = FakeCompletions(json.dumps(_valid_payload(generation_input)))
    config = BailianTextConfig(
        api_key="server-only-text-secret",
        base_url="https://workspace.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
        model="qwen3.7-plus-2026-05-26",
    )
    provider = BailianTextGenerationProvider(
        config, client=FakeOpenAIClient(completions)
    )
    provider.generate_lyrics(generation_input)
    assert completions.kwargs["model"] == "qwen3.7-plus-2026-05-26"


@pytest.mark.parametrize("fenced", [False, True])
def test_valid_five_version_json_and_optional_code_fence(fenced: bool) -> None:
    generation_input = _generation_input()
    text = json.dumps(_valid_payload(generation_input), ensure_ascii=False)
    if fenced:
        text = f"```json\n{text}\n```"
    completions = FakeCompletions(text)
    provider, _ = _provider(completions)
    result = provider.generate_lyrics(generation_input)
    assert len(result.lyrics) == 5
    assert completions.call_count == 1


@pytest.mark.parametrize(
    "mutate",
    [
        lambda payload: "{\"lyrics\": [",
        lambda payload: "not-json",
        lambda payload: json.dumps({"lyrics": payload["lyrics"][:4]}),
        lambda payload: json.dumps({"lyrics": payload["lyrics"] + [payload["lyrics"][0]]}),
        lambda payload: json.dumps(
            {
                "lyrics": [
                    {
                        **payload["lyrics"][0],
                        "sections": [{"section_type": "", "order": 1, "lines": []}],
                    },
                    *payload["lyrics"][1:],
                ]
            }
        ),
    ],
)
def test_invalid_or_truncated_response_fails_once(mutate) -> None:
    generation_input = _generation_input()
    payload = _valid_payload(generation_input)
    completions = FakeCompletions(mutate(payload))
    provider, config = _provider(completions)
    with pytest.raises(BailianTextError) as caught:
        provider.generate_lyrics(generation_input)
    assert caught.value.error_type == "TEXT_RESPONSE_INVALID"
    assert completions.call_count == 1
    assert config.api_key not in str(caught.value)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (type("TimeoutException", (Exception,), {})("server-only-text-secret"), "TEXT_TIMEOUT"),
        (
            type("AuthenticationError", (Exception,), {})("server-only-text-secret"),
            "TEXT_AUTHENTICATION_FAILED",
        ),
        (
            type("APIConnectionError", (Exception,), {})("server-only-text-secret"),
            "TEXT_PROVIDER_UNAVAILABLE",
        ),
        (RuntimeError("server-only-text-secret"), "TEXT_PROVIDER_FAILED"),
    ],
)
def test_provider_errors_are_sanitized_without_retry(
    error: Exception,
    expected: str,
) -> None:
    completions = FakeCompletions(error=error)
    provider, config = _provider(completions)
    with pytest.raises(BailianTextError) as caught:
        provider.generate_lyrics(_generation_input())
    assert caught.value.error_type == expected
    assert completions.call_count == 1
    assert config.api_key not in str(caught.value)
    assert config.api_key not in repr(caught.value)


def test_missing_usage_remains_unknown_without_fabricated_tokens() -> None:
    generation_input = _generation_input()
    completions = FakeCompletions(json.dumps(_valid_payload(generation_input)))
    provider, _ = _provider(completions)
    usage = provider.generate_lyrics(generation_input).usage
    assert usage.input_tokens is None
    assert usage.output_tokens is None
    assert usage.total_tokens is None
    assert usage.request_id == "safe-text-request-id"
    assert usage.latency_ms is not None
    assert usage.estimated_cost is None
