"""Tests for provider-neutral, privacy-bounded Prompt optimization."""

from __future__ import annotations

import json
import socket

import pytest

from music_dna_agent.ai_provider import AIProviderConfig, AITextResult, AIUsage
from music_dna_agent.prompt_optimizer import (
    MAX_OPTIMIZED_PROMPT_LENGTH,
    PromptOptimizationContext,
    PromptOptimizationError,
    build_prompt_optimization_instruction,
    optimize_prompt,
    parse_prompt_optimization_result,
)
from music_dna_agent.prompt_quality import analyze_prompt_quality

SECRET = "fake-provider-secret-never-send"
VALID_RESULT = {
    "optimized_prompt_en": (
        "2000s City Pop at 118 BPM, young male vocal, warm synths, melodic bass guitar, "
        "nostalgic and bright mood, rising pre-chorus, wide polished chorus mix"
    ),
    "explanation_zh": "保留千禧年城市流行方向，并加强副歌动态与空间混音。",
    "changes": ["强化副歌动态", "增加空间混音方向"],
}


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_network(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("network access is forbidden in Prompt optimizer tests")

    monkeypatch.setattr(socket, "create_connection", fail_network)


def _config(provider: str = "aliyun_bailian") -> AIProviderConfig:
    if provider == "openai":
        return AIProviderConfig("openai", SECRET, None, "gpt-5.6-terra")
    return AIProviderConfig(
        "aliyun_bailian",
        SECRET,
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "qwen3.7-plus",
    )


def _original_context(
    prompt: str = "City Pop, 118 BPM, young male vocal, synth",
) -> PromptOptimizationContext:
    return PromptOptimizationContext(
        source_type="original_music",
        original_prompt=prompt,
        quality_analysis=analyze_prompt_quality(prompt),
        reference_style="City Pop / Y2K Pop",
        theme="城市夜色与错过的感情",
        target_age="25–34",
        usage="短视频 Short video",
        song_name="夜色错过",
    )


def _analyzed_context() -> PromptOptimizationContext:
    prompt = "City Pop, 118 BPM, male vocal, synth bass, nostalgic"
    return PromptOptimizationContext(
        source_type="analyzed_music",
        original_prompt=prompt,
        quality_analysis=analyze_prompt_quality(prompt),
        genre="City Pop",
        emotion="Nostalgic and bright",
        vocal="Young male vocal",
        instrumentation="Warm synth, bass guitar and clean electric guitar",
        arrangement="Verse - Pre-Chorus - Chorus - Bridge - Final Chorus",
        estimated_bpm=118.0,
    )


def _response_text(payload: dict[str, object] | None = None) -> str:
    return json.dumps(payload or VALID_RESULT, ensure_ascii=False)


def test_original_context_compiles_only_allowed_creative_information() -> None:
    instruction = build_prompt_optimization_instruction(_original_context())

    assert '"source_type":"original_music"' in instruction
    assert '"reference_style":"City Pop / Y2K Pop"' in instruction
    assert '"theme":"城市夜色与错过的感情"' in instruction
    assert '"target_age":"25–34"' in instruction
    assert '"usage":"短视频 Short video"' in instruction
    assert '"song_name":"夜色错过"' in instruction
    assert '"genre"' not in instruction


def test_analyzed_context_compiles_only_music_dna_and_bpm() -> None:
    instruction = build_prompt_optimization_instruction(_analyzed_context())

    assert '"source_type":"analyzed_music"' in instruction
    for evidence in (
        '"genre":"City Pop"',
        '"emotion":"Nostalgic and bright"',
        '"vocal":"Young male vocal"',
        '"instrumentation":"Warm synth, bass guitar and clean electric guitar"',
        '"arrangement":"Verse - Pre-Chorus - Chorus - Bridge - Final Chorus"',
        '"estimated_bpm":118.0',
    ):
        assert evidence in instruction
    assert '"theme"' not in instruction
    assert '"song_name"' not in instruction


def test_quality_recognition_suggestions_and_warnings_are_included() -> None:
    context = _original_context("City Pop\nNegative: no guitars")
    instruction = build_prompt_optimization_instruction(context)

    assert '"recognized"' in instruction
    assert '"style":["City Pop"]' in instruction
    assert '"suggestions"' in instruction
    assert "Add a tempo direction or approximate BPM." in instruction
    assert '"warnings"' in instruction
    assert "separate Negative Prompt box" in instruction
    assert "no guitars" not in instruction


def test_request_excludes_credentials_and_unrelated_private_data() -> None:
    instruction = build_prompt_optimization_instruction(_original_context())
    unrelated_values = (
        SECRET,
        "raw-audio-bytes-sentinel",
        "/private/user/song.wav",
        "sqlite-row-sentinel",
        "template-object-sentinel",
        "session-state-sentinel",
        "whisper-transcript-sentinel",
        "complete-lyrics-sentinel",
    )
    assert all(value not in instruction for value in unrelated_values)


@pytest.mark.parametrize("provider", ["aliyun_bailian", "openai"])
def test_supported_fake_provider_returns_result_with_usage_in_one_call(
    provider: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[AIProviderConfig, str]] = []
    config = _config(provider)
    usage = AIUsage(120, 80, 200, config.provider, config.model)

    def fake_generate_text(received_config: AIProviderConfig, instruction: str) -> AITextResult:
        calls.append((received_config, instruction))
        return AITextResult(_response_text(), usage)

    monkeypatch.setattr("music_dna_agent.prompt_optimizer.generate_text", fake_generate_text)
    result = optimize_prompt(config, _original_context())

    assert len(calls) == 1
    assert calls[0][0] is config
    assert SECRET not in calls[0][1]
    assert result.optimized_prompt_en == VALID_RESULT["optimized_prompt_en"]
    assert result.explanation_zh == VALID_RESULT["explanation_zh"]
    assert result.changes == tuple(VALID_RESULT["changes"])
    assert result.usage == usage


def test_json_code_fence_is_supported() -> None:
    result = parse_prompt_optimization_result(f"```json\n{_response_text()}\n```")
    assert result.changes == tuple(VALID_RESULT["changes"])


@pytest.mark.parametrize("response", ["not-json", "[]", "", "   "])
def test_invalid_json_or_empty_response_fails_safely(response: str) -> None:
    with pytest.raises(PromptOptimizationError) as captured:
        parse_prompt_optimization_result(response)
    if response.strip():
        assert response not in str(captured.value)
    assert SECRET not in str(captured.value)


@pytest.mark.parametrize(
    "payload",
    [
        {"optimized_prompt_en": "City Pop, 118 BPM", "explanation_zh": "解释"},
        {
            "optimized_prompt_en": "City Pop, 118 BPM",
            "explanation_zh": "解释",
            "changes": "增加动态",
        },
        {
            "optimized_prompt_en": "City Pop, 118 BPM",
            "explanation_zh": "解释",
            "changes": [],
        },
        {
            **VALID_RESULT,
            "negative_prompt": "no guitars",
        },
        {
            **VALID_RESULT,
            "lyrics": "[Verse] secret lyrics",
        },
    ],
)
def test_missing_wrong_or_extra_business_fields_are_rejected(payload: dict[str, object]) -> None:
    with pytest.raises(PromptOptimizationError):
        parse_prompt_optimization_result(_response_text(payload))


def test_overlong_optimized_prompt_is_rejected() -> None:
    payload = {**VALID_RESULT, "optimized_prompt_en": "City Pop " * 200}
    assert len(str(payload["optimized_prompt_en"])) > MAX_OPTIMIZED_PROMPT_LENGTH
    with pytest.raises(PromptOptimizationError, match="too long"):
        parse_prompt_optimization_result(_response_text(payload))


@pytest.mark.parametrize(
    "optimized_prompt",
    [
        "City Pop, 118 BPM\n[Verse]\nI walk alone tonight",
        "City Pop, 118 BPM\nLyrics: I walk alone tonight",
        "City Pop, 118 BPM, Negative Prompt: no guitars",
        "City Pop, 118 BPM, Exclude: harsh vocals",
    ],
)
def test_lyrics_and_exclusion_content_are_rejected(optimized_prompt: str) -> None:
    payload = {**VALID_RESULT, "optimized_prompt_en": optimized_prompt}
    with pytest.raises(PromptOptimizationError):
        parse_prompt_optimization_result(_response_text(payload))


def test_source_lyrics_are_rejected_before_any_provider_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called = False

    def fake_generate_text(*_args: object) -> AITextResult:
        nonlocal called
        called = True
        raise AssertionError("provider must not be called")

    monkeypatch.setattr("music_dna_agent.prompt_optimizer.generate_text", fake_generate_text)
    with pytest.raises(PromptOptimizationError, match="appears to contain lyrics"):
        optimize_prompt(_config(), _original_context("City Pop\n[Verse]\nsecret lyric"))
    assert called is False


def test_provider_failure_is_sanitized_without_leaking_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failing_generate_text(*_args: object) -> AITextResult:
        raise RuntimeError(f"provider failed with {SECRET}")

    monkeypatch.setattr("music_dna_agent.prompt_optimizer.generate_text", failing_generate_text)
    with pytest.raises(PromptOptimizationError, match="request failed") as captured:
        optimize_prompt(_config(), _original_context())
    assert SECRET not in str(captured.value)
