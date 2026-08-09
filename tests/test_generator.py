"""Tests for Suno prompt and lyric direction generation."""

from music_dna_agent.analyzer import AnalysisContext, SongReference, analyze_song
from music_dna_agent.generator import (
    evaluate_suno_prompt,
    generate_audio_negative_prompt,
    generate_audio_suno_prompt,
    generate_creative_package,
    generate_suno_prompt,
)


def test_suno_prompt_contains_every_required_section() -> None:
    context = AnalysisContext(target_age="25–34", usage="个人创作", theme="故乡")
    song = SongReference("回到小村落", "中文民谣")
    dna = analyze_song(song, context)

    prompt = generate_suno_prompt(dna)

    for field in (
        "Style:",
        "Tempo:",
        "Vocal:",
        "Instrumentation:",
        "Mood:",
        "Arrangement:",
        "Dynamics:",
        "Production:",
    ):
        assert field in prompt
    assert "Negative:" not in prompt
    assert evaluate_suno_prompt(prompt).score == 100


def test_creative_package_generates_three_lyric_sections() -> None:
    context = AnalysisContext(target_age="25–34", usage="个人创作", theme="回到故乡")
    song = SongReference("回到小村落", "中文民谣")
    dna = analyze_song(song, context)

    package = generate_creative_package(song, dna, context)

    assert "Style:" in package.suno_prompt
    assert "主歌 Verse" in package.lyrics.verse
    assert "副歌 Chorus" in package.lyrics.chorus
    assert "桥段 Bridge" in package.lyrics.bridge


def test_audio_prompt_separates_bpm_and_negative_fields() -> None:
    context = AnalysisContext(target_age="25–34", usage="个人创作", theme="故乡")
    dna = analyze_song(SongReference("回到小村落", "中文民谣"), context)

    prompt = generate_audio_suno_prompt(dna, 115, "回到故乡")
    negative_prompt = generate_audio_negative_prompt(dna)

    assert "Tempo: 115 BPM" in prompt
    assert "Negative:" not in prompt
    assert "Lyrics:" in prompt
    assert "no muddy mix" in negative_prompt


def test_prompt_quality_reports_incomplete_or_mixed_prompts() -> None:
    report = evaluate_suno_prompt("Style: pop\nNegative: no guitars")

    assert report.score < 50
    assert "Tempo:" in report.missing_fields
    assert any("separate" in warning for warning in report.warnings)
