"""Tests for deterministic local music DNA analysis."""

import pytest

from music_dna_agent.analyzer import (
    AnalysisContext,
    SongReference,
    analyze_song,
    analyze_songs,
)


def test_village_example_returns_required_dna_fields() -> None:
    context = AnalysisContext(target_age="25–34", usage="个人创作", theme="故乡与回忆")

    result = analyze_song(SongReference("回到小村落", "中文民谣"), context)

    assert "folk-pop" in result.genre
    assert "nostalgic" in result.emotion
    assert "bamboo flute" in result.instrument
    assert "EDM" in result.negative_elements
    assert set(result.to_dict()) == {
        "genre",
        "emotion",
        "vocal",
        "instrument",
        "structure",
        "audience",
        "negative_elements",
    }


def test_multiple_songs_are_analyzed_independently_and_in_order() -> None:
    songs = [SongReference("故乡", "民谣"), SongReference("向前", "摇滚")]
    context = AnalysisContext(target_age="18–24", usage="现场", theme="成长")

    results = analyze_songs(songs, context)

    assert len(results) == 2
    assert "folk-pop" in results[0].genre
    assert results[1].genre == "Mandarin pop-rock"


def test_generic_song_uses_supplied_style() -> None:
    context = AnalysisContext(target_age="35–44", usage="个人创作", theme="陪伴")

    result = analyze_song(SongReference("普通的一天", "City Pop"), context)

    assert result.genre == "City Pop"
    assert "陪伴" in result.emotion


def test_empty_inputs_are_rejected() -> None:
    context = AnalysisContext(target_age="25–34", usage="个人创作", theme="")

    with pytest.raises(ValueError, match="Song name"):
        analyze_song(SongReference("  "), context)
    with pytest.raises(ValueError, match="At least one"):
        analyze_songs([], context)

