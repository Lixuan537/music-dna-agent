"""Tests for parsing AI-generated original music packages."""

import pytest

from music_dna_agent.ai_generation import AILyricDraft, _parse_result, generate_original_with_ai
from music_dna_agent.ai_provider import AIProviderConfig, AITextResult, AIUsage
from music_dna_agent.analyzer import AnalysisContext, SongReference

PACKAGE_JSON = (
    '{"suno_prompt":"Style: folk, BPM: 88",'
    '"negative_prompt":"no EDM",'
    '"lyrics":['
    '{"title":"村口","lyrics":"[Verse]\\n归途"},'
    '{"title":"旧灯","lyrics":"[Verse]\\n晚风"}]}'
)


def _config(provider: str) -> AIProviderConfig:
    if provider == "openai":
        return AIProviderConfig("openai", "fake-key", None, "gpt-5.6-terra")
    return AIProviderConfig(
        "aliyun_bailian",
        "fake-key",
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "qwen3.7-plus",
    )


def test_parse_ai_result_requires_two_lyrics() -> None:
    result = _parse_result(
        """{
          "suno_prompt": "Style: pop, Tempo: 92 BPM",
          "negative_prompt": "no EDM drops, no harsh vocals",
          "lyrics": [
            {"title": "第一版", "lyrics": "[Verse]\\n清晨"},
            {"title": "第二版", "lyrics": "[Verse]\\n夜晚"}
          ]
        }"""
    )

    assert len(result.lyrics) == 2
    assert "no EDM" in result.negative_prompt


def test_parse_ai_result_rejects_wrong_lyric_count() -> None:
    with pytest.raises(ValueError, match="exactly two"):
        _parse_result(
            '{"suno_prompt":"x","negative_prompt":"y","lyrics":[{"title":"a","lyrics":"b"}]}'
        )


@pytest.mark.parametrize("provider", ["openai", "aliyun_bailian"])
def test_generate_original_uses_provider_and_preserves_usage(
    provider: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}
    config = _config(provider)
    usage = AIUsage(120, 80, 200, config.provider, config.model)

    def fake_generate_text(received_config: AIProviderConfig, prompt: str) -> AITextResult:
        captured["config"] = received_config
        captured["prompt"] = prompt
        return AITextResult(PACKAGE_JSON, usage)

    monkeypatch.setattr("music_dna_agent.ai_generation.generate_text", fake_generate_text)
    result = generate_original_with_ai(
        config,
        SongReference(name="回到小村落", style="民谣"),
        AnalysisContext(target_age="25–34", usage="个人创作", theme="故乡"),
        previous_lyrics=[AILyricDraft(title="旧版本", lyrics="内容")],
    )

    assert captured["config"] is config
    assert "Create two clearly different drafts" in str(captured["prompt"])
    assert len(result.lyrics) == 2
    assert result.usage == usage


def test_generate_original_invalid_json_fails_without_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = _config("aliyun_bailian")
    monkeypatch.setattr(
        "music_dna_agent.ai_generation.generate_text",
        lambda *_args: AITextResult(
            "not-json",
            AIUsage(None, None, None, config.provider, config.model),
        ),
    )
    with pytest.raises(ValueError):
        generate_original_with_ai(
            config,
            SongReference(name="测试", style="流行"),
            AnalysisContext(target_age="25–34", usage="个人创作", theme="成长"),
        )
