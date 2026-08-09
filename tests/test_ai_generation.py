"""Tests for parsing AI-generated original music packages."""

from types import SimpleNamespace

import pytest

from music_dna_agent.ai_generation import AILyricDraft, _parse_result, generate_original_with_ai
from music_dna_agent.analyzer import AnalysisContext, SongReference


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


def test_generate_original_calls_responses_with_reasoning(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    class FakeResponses:
        def create(self, **kwargs: object) -> SimpleNamespace:
            captured.update(kwargs)
            return SimpleNamespace(
                output_text=(
                    '{"suno_prompt":"Style: folk, BPM: 88",'
                    '"negative_prompt":"no EDM",'
                    '"lyrics":['
                    '{"title":"村口","lyrics":"[Verse]\\n归途"},'
                    '{"title":"旧灯","lyrics":"[Verse]\\n晚风"}]}'
                )
            )

    fake_client = SimpleNamespace(responses=FakeResponses())

    def fake_create_client(api_key: str) -> SimpleNamespace:
        captured["api_key"] = api_key
        return fake_client

    monkeypatch.setattr("music_dna_agent.ai_generation._create_client", fake_create_client)
    result = generate_original_with_ai(
        "test-key",
        "gpt-5.6-terra",
        SongReference(name="回到小村落", style="民谣"),
        AnalysisContext(target_age="25–34", usage="个人创作", theme="故乡"),
        previous_lyrics=[AILyricDraft(title="旧版本", lyrics="内容")],
    )

    assert captured["api_key"] == "test-key"
    assert captured["model"] == "gpt-5.6-terra"
    assert captured["reasoning"] == {"effort": "medium"}
    assert "Create two clearly different drafts" in str(captured["input"])
    assert len(result.lyrics) == 2


def test_generate_original_rejects_blank_api_key() -> None:
    with pytest.raises(ValueError, match="required"):
        generate_original_with_ai(
            " ",
            "gpt-5.6-terra",
            SongReference(name="测试", style="流行"),
            AnalysisContext(target_age="25–34", usage="个人创作", theme="成长"),
        )
