"""Tests for local, format-tolerant Suno prompt quality analysis."""

import socket

import pytest

from music_dna_agent.generator import evaluate_suno_prompt
from music_dna_agent.prompt_quality import (
    PromptQualityAnalysis,
    PromptQualityAnalyzer,
    RuleBasedPromptQualityAnalyzer,
    analyze_prompt_quality,
)


def test_natural_language_prompt_recognizes_core_information_without_headings() -> None:
    prompt = (
        "2000s City Pop, 118 BPM, young male vocal, warm synth / bass guitar, "
        "nostalgic and bright mood"
    )
    report = analyze_prompt_quality(prompt)

    assert report.recognized.style == ("2000s City Pop",)
    assert report.recognized.tempo == ("118 BPM",)
    assert report.recognized.vocal == ("young male vocal",)
    assert report.recognized.instrumentation == ("synth", "bass guitar")
    assert report.recognized.mood == ("nostalgic", "bright")
    assert not evaluate_suno_prompt(prompt).missing_fields


def test_city_pop_and_y2k_pop_are_both_recognized() -> None:
    styles = analyze_prompt_quality("City Pop / Y2K Pop").recognized.style
    assert styles == ("City Pop", "Y2K Pop")


def test_synth_bass_and_guitar_are_separate_instrument_evidence() -> None:
    instruments = analyze_prompt_quality("synth / bass / guitar").recognized.instrumentation
    assert instruments == ("synth", "bass", "guitar")


def test_chinese_prompt_recognizes_all_supported_dimensions() -> None:
    report = analyze_prompt_quality(
        "千禧年流行，118 BPM，年轻男声，合成器、贝斯和电吉他，怀旧明亮，"
        "主歌到副歌递进并进入高潮，宽广声场与温暖混音"
    )
    recognized = report.recognized

    assert recognized.style
    assert recognized.tempo == ("118 BPM",)
    assert recognized.vocal
    assert len(recognized.instrumentation) == 3
    assert {"怀旧", "明亮"} <= set(recognized.mood)
    assert recognized.arrangement
    assert recognized.dynamics
    assert recognized.production


def test_mixed_language_and_lowercase_labels_do_not_require_fixed_format() -> None:
    report = analyze_prompt_quality(
        "style: j-pop, tempo: mid-tempo, vocal: 年轻女声, "
        "instrumentation: piano, mood: dreamy"
    )
    recognized = report.recognized

    assert recognized.style == ("j-pop",)
    assert recognized.tempo == ("mid-tempo",)
    assert recognized.vocal == ("年轻女声",)
    assert recognized.instrumentation == ("piano",)
    assert recognized.mood == ("dreamy",)


def test_analysis_returns_constructive_suggestions_instead_of_missing_fields() -> None:
    report = analyze_prompt_quality("City Pop with warm synth")

    assert report.recognized.style == ("City Pop",)
    assert report.recognized.instrumentation == ("synth",)
    assert "Add an energy build or climax dynamic." in report.suggestions
    assert "Add production, mix, or spatial direction." in report.suggestions
    assert not hasattr(report, "missing_fields")
    assert not hasattr(report, "score")


def test_empty_prompt_is_safe_and_explainable() -> None:
    report = analyze_prompt_quality("")

    assert report.recognized.is_empty()
    assert report.suggestions
    assert report.warnings == ("The prompt is empty; start with one musical direction.",)


def test_negative_prompt_risk_is_case_and_punctuation_tolerant() -> None:
    report = analyze_prompt_quality("city pop\nnegative： no guitars")
    assert any("separate Negative Prompt" in warning for warning in report.warnings)


def test_analysis_does_not_modify_original_prompt() -> None:
    prompt = "  City Pop, 118 BPM, Young Male Vocal  "
    original = prompt
    analyze_prompt_quality(prompt)
    assert prompt == original


def test_default_analyzer_never_opens_a_network_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_network(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("network access is forbidden")

    monkeypatch.setattr(socket, "create_connection", fail_network)
    report = analyze_prompt_quality("City Pop, 118 BPM, male vocal, synth")
    assert report.recognized.has_core_information()


def test_future_analyzer_can_use_the_same_interface() -> None:
    class FakeEnhancedAnalyzer:
        def analyze(self, prompt: str) -> PromptQualityAnalysis:
            assert prompt == "future prompt"
            return RuleBasedPromptQualityAnalyzer().analyze("Jazz, 90 BPM")

    analyzer: PromptQualityAnalyzer = FakeEnhancedAnalyzer()
    report = analyze_prompt_quality("future prompt", analyzer=analyzer)
    assert report.recognized.style == ("Jazz",)
