"""Tests for five-version lyric generation."""

import pytest

from music_dna_agent.lyric_versions import extract_theme_words, generate_five_lyric_versions


def test_generates_five_distinct_structured_lyrics() -> None:
    transcript = "故乡的风吹过小村落 我想起小时候的月光 故乡一直在心里"

    versions = generate_five_lyric_versions(transcript)

    assert len(versions) == 5
    assert len({version.title for version in versions}) == 5
    assert all(version.verse and version.chorus and version.bridge for version in versions)


def test_theme_extraction_and_empty_transcript() -> None:
    assert extract_theme_words("远方 远方 月光")
    with pytest.raises(ValueError, match="empty"):
        generate_five_lyric_versions("  ")

