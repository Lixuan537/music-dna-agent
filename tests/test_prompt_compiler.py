from __future__ import annotations

from typing import Optional

from cloud_gateway.prompt_compiler import (
    CHINESE_REFERENCE_NOTE,
    MAX_PROMPT_CHARACTERS,
    build_instruction_plan,
    compile_professional_suno_prompt,
)
from cloud_gateway.providers.bailian_audio import _analysis_instruction
from cloud_gateway.providers.fake_audio import FakeAudioUnderstandingProvider
from cloud_gateway.resolver import resolve_music_dna
from cloud_gateway.schemas import (
    AudioProviderInput,
    InferredValue,
    InstrumentObservation,
    VocalObservation,
)


def _resolved(local_bpm: Optional[float] = None):  # noqa: UP045
    provider = FakeAudioUnderstandingProvider()
    result = provider.analyze(AudioProviderInput(audio_hash="0" * 64, duration_seconds=205))
    return resolve_music_dna(local_bpm, result.music_dna)


def test_cultural_field_is_readable_and_fake_provider_populates_it() -> None:
    resolved = _resolved()
    cultural = resolved.music_dna.cultural_regional_influence
    assert cultural.status == "probable"
    assert "regional Chinese folk" in str(cultural.value)


def test_legacy_music_dna_without_cultural_field_defaults_to_unknown() -> None:
    resolved = _resolved()
    raw = resolved.music_dna.model_dump()
    raw.pop("cultural_regional_influence")
    restored = type(resolved.music_dna).model_validate(raw)
    assert restored.cultural_regional_influence.status == "unknown"
    assert restored.cultural_regional_influence.value is None


def test_bailian_instruction_checks_culture_without_forcing_ethnicity() -> None:
    instruction = _analysis_instruction("")
    assert "cultural_regional_influence" in instruction
    assert "Do not force a cultural or ethnic interpretation" in instruction
    assert "Never name a specific ethnic group or region unless" in instruction
    assert "welcoming and hospitality feeling" in instruction


def test_unknown_and_low_confidence_information_do_not_enter_prompt() -> None:
    resolved = _resolved()
    resolved.music_dna.cultural_regional_influence = InferredValue(
        value="unsupported regional claim",
        status="unknown",
        confidence=None,
        source="test",
    )
    resolved.music_dna.production = InferredValue(
        value="117ms compressor release",
        status="probable",
        confidence="low",
        source="test",
    )
    result = compile_professional_suno_prompt(resolved)
    assert "unsupported regional claim" not in result.prompt_en
    assert "117ms" not in result.prompt_en
    assert "unknown" not in result.prompt_en.lower()


def test_probable_cultural_information_uses_cautious_wording() -> None:
    result = compile_professional_suno_prompt(_resolved())
    assert "with hints of" in result.prompt_en
    assert "regional Chinese folk" in result.prompt_en
    assert "倾向" in result.reference_zh


def test_identity_deduplicates_and_limits_mood_descriptors() -> None:
    resolved = _resolved()
    resolved.music_dna.mood = InferredValue(
        value=["bright", "bright", "uplifting", "positive", "hopeful", "optimistic"],
        status="known",
        confidence="high",
        source="test",
    )
    result = compile_professional_suno_prompt(resolved)
    assert result.prompt_en.count("bright") == 1
    assert "positive" not in result.prompt_en
    assert "hopeful" not in result.prompt_en


def test_vocal_details_compile_timbre_register_intensity_and_chorus_layers() -> None:
    resolved = _resolved()

    def detail(value: str) -> InferredValue:
        return InferredValue(
            value=value,
            status="known",
            confidence="high",
            source="test",
        )

    resolved.music_dna.vocal_details = VocalObservation(
        vocal_present="known",
        gender_presentation=detail("Female"),
        vocal_register=detail("Mid-to-High"),
        timbre=detail("Bright, Clear, Polished"),
        delivery=detail("Confident, Rhythmic, Melodic"),
        articulation=detail("Crisp and clear enunciation"),
        breathiness=detail("Minimal, controlled"),
        intensity=detail("Dynamic, increasing towards chorus"),
        layering=detail("Significant layering in choruses"),
        backing_vocal=detail("Present as harmonies and ad-libs"),
        melodic_behavior=detail("Stepwise motion with occasional leaps for emphasis"),
    )
    result = compile_professional_suno_prompt(resolved)
    assert "Female" in result.prompt_en
    assert "Mid-to-High" in result.prompt_en
    assert "Bright, Clear, Polished" in result.prompt_en
    assert "Dynamic, increasing towards chorus" in result.prompt_en
    assert "mainly around the chorus hook" in result.prompt_en


def test_instrument_details_compile_roles_instead_of_a_bare_list() -> None:
    resolved = _resolved()
    resolved.music_dna.instrument_details = [
        InstrumentObservation(
            name="Rhodes",
            role="harmonic bed in the verses",
            prominence="core",
            character="electronic",
            status="known",
            confidence="high",
            evidence=["audible throughout verses"],
        )
    ]
    result = compile_professional_suno_prompt(resolved)
    assert "use Rhodes for harmonic bed in the verses" in result.prompt_en
    assert "harmonic bed in the verses" in result.prompt_en
    assert "Rhodes" in result.reference_zh


def test_sections_compile_to_arrangement_actions_without_timestamps_or_arrows() -> None:
    result = compile_professional_suno_prompt(_resolved())
    assert "Open the Intro" in result.prompt_en
    assert "Expand into the Chorus" in result.prompt_en
    assert "->" not in result.prompt_en
    assert "0:" not in result.prompt_en
    assert "evidence" not in result.prompt_en.lower()
    assert "confidence" not in result.prompt_en.lower()


def test_melodic_behavior_is_only_emitted_when_reliable_evidence_exists() -> None:
    resolved = _resolved()
    resolved.music_dna.hook = InferredValue(
        value=None,
        status="unknown",
        confidence=None,
        source="test",
    )
    assert not build_instruction_plan(resolved).melodic_behavior
    resolved.music_dna.hook = InferredValue(
        value="short repeated chorus refrain",
        status="known",
        confidence="high",
        source="test",
    )
    prompt = compile_professional_suno_prompt(resolved).prompt_en
    assert "short repeated chorus refrain" in prompt
    assert "five-note" not in prompt
    assert "descending fourth" not in prompt


def test_dynamics_production_and_evidence_bound_constraints() -> None:
    resolved = _resolved()
    resolved.music_dna.dynamics = InferredValue(
        value="controlled climax with arrangement-led lift",
        status="known",
        confidence="high",
        source="test",
    )
    result = compile_professional_suno_prompt(resolved)
    assert "Shape the dynamic build and release" in result.prompt_en
    assert "Avoid an oversized anthem-like climax" in result.prompt_en
    assert "117ms" not in result.prompt_en


def test_bpm_is_included_when_resolved_and_omitted_on_conflict() -> None:
    compatible = compile_professional_suno_prompt(_resolved(82.0)).prompt_en
    conflict_dna = _resolved(161.9)
    conflict_dna.music_dna.tempo.value = 128.0
    conflict = compile_professional_suno_prompt(
        resolve_music_dna(161.9, conflict_dna.music_dna)
    ).prompt_en
    assert "approximately 82 BPM" in compatible
    assert "BPM" not in conflict
    assert "121" not in conflict


def test_prompt_is_bounded_and_chinese_uses_the_same_instruction_dimensions() -> None:
    resolved = _resolved()
    long_change = "dense but reliable instrumental development " * 20
    for section in resolved.music_dna.sections:
        section.instrumentation_change = long_change
    result = compile_professional_suno_prompt(resolved)
    assert len(result.prompt_en) <= MAX_PROMPT_CHARACTERS
    assert result.included_dimensions
    assert result.reference_zh.endswith(CHINESE_REFERENCE_NOTE)
    assert "无需复制到 Suno" in result.reference_zh


def test_complete_chinese_reference_translates_controlled_music_prose() -> None:
    resolved = _resolved()
    resolved.music_dna.groove = InferredValue(
        value="Driving four-on-the-floor dance beat with syncopated synth bass",
        status="known",
        confidence="high",
        source="test",
    )
    result = compile_professional_suno_prompt(resolved)
    assert "中国地域民俗音乐色彩" in result.reference_zh
    assert "四拍落地" in result.reference_zh
    assert "laid-back" not in result.reference_zh
    assert "unknown" not in result.reference_zh.lower()
