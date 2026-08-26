"""Measured-fact and AI tempo reconciliation plus deterministic Prompt tests."""

from cloud_gateway.orchestrator import compile_suno_prompt
from cloud_gateway.providers import FakeAudioUnderstandingProvider
from cloud_gateway.resolver import resolve_music_dna
from cloud_gateway.schemas import AudioProviderInput, InferredValue


def _dna(ai_bpm: float):
    result = FakeAudioUnderstandingProvider().analyze(
        AudioProviderInput(audio_hash="0" * 64, duration_seconds=180)
    )
    result.music_dna.tempo = InferredValue(
        value=ai_bpm,
        status="probable",
        confidence="medium",
        evidence=["rhythmic pulse near timestamp 00:30"],
        source="aliyun_bailian",
    )
    return result.music_dna


def test_tempo_resolver_handles_compatible_double_half_and_conflict() -> None:
    assert resolve_music_dna(82, _dna(81)).tempo.relationship == "compatible"
    assert resolve_music_dna(82, _dna(164)).tempo.relationship == "possible_double_time"
    assert resolve_music_dna(164, _dna(82)).tempo.relationship == "possible_half_time"
    conflict = resolve_music_dna(82, _dna(123)).tempo
    assert conflict.relationship == "conflict"
    assert conflict.resolved_bpm is None
    assert conflict.local_estimated_bpm == 82
    assert conflict.ai_estimated_bpm == 123


def test_prompt_compiler_uses_reliable_music_fields_and_omits_analysis_metadata() -> None:
    dna = _dna(81)
    dna.hook = InferredValue(value=None, status="unknown", source="aliyun_bailian")
    prompt = compile_suno_prompt(resolve_music_dna(82, dna))
    for expected in (
        "Mandopop",
        "approximately 81.5 BPM",
        "male-presenting",
        "electric guitar",
        "nostalgic",
        "late-night",
        "gradual layering",
        "slightly vintage",
    ):
        assert expected in prompt
    for forbidden in ("confidence", "evidence", "timestamp", "unknown", "rhythmic pulse"):
        assert forbidden not in prompt.lower()
