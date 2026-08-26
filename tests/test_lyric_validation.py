from copy import deepcopy

from cloud_gateway.lyric_validation import validate_lyric_versions
from cloud_gateway.providers.fake_audio import FakeAudioUnderstandingProvider
from cloud_gateway.providers.fake_text import VERSION_TYPES, FakeTextGenerationProvider
from cloud_gateway.resolver import resolve_music_dna
from cloud_gateway.schemas import (
    AudioProviderInput,
    FullLyricVersion,
    LyricGenerationInput,
)


def _versions(structure: list[str]) -> list[FullLyricVersion]:
    audio = FakeAudioUnderstandingProvider().analyze(
        AudioProviderInput(audio_hash="0" * 64, duration_seconds=180)
    )
    generation_input = LyricGenerationInput(
        music_dna=audio.music_dna,
        resolved_music_dna=resolve_music_dna(None, audio.music_dna),
        lyric_dna=audio.lyric_dna,
        professional_prompt="Professional prompt",
        target_structure=structure,
    )
    return FakeTextGenerationProvider().generate_lyrics(generation_input).lyrics


def _codes(versions: list[FullLyricVersion], structure: list[str], reference: str = ""):
    return {
        issue.code
        for issue in validate_lyric_versions(
            versions,
            target_structure=structure,
            reference_lyrics=reference,
        )
    }


def test_dynamic_schema_supports_no_prechorus_and_postchorus() -> None:
    structure = ["Verse 1", "Chorus", "Post-Chorus", "Verse 2", "Outro"]
    versions = _versions(structure)
    assert len(versions) == 5
    assert versions[0].structure_summary == structure
    assert [section.section_type for section in versions[0].sections] == structure
    assert "Pre-Chorus" not in versions[0].render_lyrics()
    assert "[Post-Chorus]" in versions[0].render_lyrics()


def test_instrumental_and_intro_can_be_empty() -> None:
    structure = ["Intro", "Verse", "Instrumental", "Chorus"]
    versions = _versions(structure)
    assert versions[0].sections[0].lines == []
    assert versions[0].sections[2].lines == []
    assert "EMPTY_LYRIC_SECTION" not in _codes(versions, structure)


def test_validator_requires_exactly_five_unique_version_types() -> None:
    structure = ["Verse", "Chorus"]
    versions = _versions(structure)
    assert "LYRIC_VERSION_COUNT" in _codes(versions[:4], structure)
    duplicate = deepcopy(versions)
    duplicate[1].version_type = duplicate[0].version_type
    codes = _codes(duplicate, structure)
    assert "DUPLICATE_VERSION_TYPE" in codes
    assert "VERSION_TYPES_INCOMPLETE" in codes


def test_validator_checks_dynamic_target_structure() -> None:
    structure = ["Verse", "Post-Chorus", "Outro"]
    versions = _versions(structure)
    versions[0].sections.pop(1)
    assert "TARGET_STRUCTURE_MISMATCH" in _codes(versions, structure)


def test_validator_reports_repeated_long_lines_and_density() -> None:
    structure = ["Verse", "Chorus"]
    versions = _versions(structure)
    long_line = "这是一句非常非常长而且不断继续延伸到几乎没有呼吸位置的测试歌词"
    versions[0].sections[0].lines = [long_line] * 13
    codes = _codes(versions, structure)
    assert "LONG_LINES_REPEATED" in codes
    assert "SECTION_DENSITY_HIGH" in codes


def test_hook_focus_requires_short_or_repeated_chorus_strategy() -> None:
    structure = ["Verse", "Chorus"]
    versions = _versions(structure)
    hook = next(version for version in versions if version.version_type == "hook_focus")
    hook.sections[1].lines = [
        "这一行刻意写得很长而且完全不重复任何句子",
        "另一行同样保持很长且不使用任何短句策略",
    ]
    assert "HOOK_STRATEGY_WEAK" in _codes(versions, structure)


def test_versions_that_only_change_a_few_words_are_rejected() -> None:
    structure = ["Verse", "Chorus"]
    versions = _versions(structure)
    versions[1].sections = deepcopy(versions[0].sections)
    assert "VERSIONS_TOO_SIMILAR" in _codes(versions, structure)


def test_reference_copy_detection_handles_near_copy_but_ignores_common_phrase() -> None:
    structure = ["Verse", "Chorus"]
    versions = _versions(structure)
    versions[0].sections[0].lines[0] = "我站在你的门前等了很久"
    assert "REFERENCE_COPY_RISK" in _codes(
        versions, structure, "我站在你的门口等了很久"
    )
    clean = _versions(structure)
    assert "REFERENCE_COPY_RISK" not in _codes(clean, structure, "我爱你\n回家吧")


def test_fake_provider_uses_one_call_for_exactly_five_dynamic_versions() -> None:
    structure = ["Intro", "Verse", "Post-Chorus", "Outro"]
    audio = FakeAudioUnderstandingProvider().analyze(
        AudioProviderInput(audio_hash="1" * 64, duration_seconds=180)
    )
    provider = FakeTextGenerationProvider()
    result = provider.generate_lyrics(
        LyricGenerationInput(
            audio.music_dna,
            resolve_music_dna(None, audio.music_dna),
            audio.lyric_dna,
            "prompt",
            structure,
        )
    )
    assert provider.call_count == 1
    assert len(result.lyrics) == 5
    assert {version.version_type for version in result.lyrics} == set(VERSION_TYPES)
    assert result.usage.model == "fake-text-v2"
