"""End-to-end uploaded audio analysis pipeline."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable, Optional

import numpy as np

from music_dna_agent.acoustic import (
    AcousticFeatures,
    analyze_audio_bytes,
    create_music_dna_from_audio,
)
from music_dna_agent.analyzer import MusicDNA
from music_dna_agent.generator import generate_audio_negative_prompt, generate_audio_suno_prompt
from music_dna_agent.lyric_versions import LyricVersion, generate_five_lyric_versions
from music_dna_agent.transcription import LyricsTranscript, transcribe_waveform

Transcriber = Callable[[np.ndarray], LyricsTranscript]
ProgressCallback = Callable[[int, str, Optional[float]], None]


@dataclass(frozen=True)
class UploadedAudioAnalysis:
    """All outputs generated from one local audio upload."""

    file_name: str
    features: AcousticFeatures
    dna: MusicDNA
    transcript: LyricsTranscript
    reference_lyrics: str
    lyric_source: str
    lyric_versions: list[LyricVersion]
    suno_prompt: str
    negative_prompt: str


def analyze_uploaded_audio(
    audio_bytes: bytes,
    file_name: str,
    transcriber: Transcriber = transcribe_waveform,
    accurate_lyrics: str = "",
    progress_callback: ProgressCallback | None = None,
) -> UploadedAudioAnalysis:
    """Decode, measure, transcribe and generate five lyric drafts."""
    report = progress_callback or (lambda _percent, _stage, _estimate=None: None)
    report(5, "decoding", None)
    waveform, features = analyze_audio_bytes(audio_bytes, file_name)
    estimated_seconds = max(25.0, features.duration_seconds * 1.8 + 15.0)
    report(25, "acoustic", estimated_seconds)
    report(35, "transcribing", estimated_seconds)
    transcript = transcriber(waveform)
    report(82, "lyrics", estimated_seconds)
    reference_lyrics = accurate_lyrics.strip() or transcript.text.strip()
    lyric_source = "accurate_upload" if accurate_lyrics.strip() else "recognized"
    dna = create_music_dna_from_audio(features, has_lyrics=bool(reference_lyrics))
    lyric_versions = (
        generate_five_lyric_versions(reference_lyrics) if reference_lyrics else []
    )
    report(94, "prompt", estimated_seconds)
    result = UploadedAudioAnalysis(
        file_name=file_name,
        features=features,
        dna=dna,
        transcript=transcript,
        reference_lyrics=reference_lyrics,
        lyric_source=lyric_source,
        lyric_versions=lyric_versions,
        suno_prompt=generate_audio_suno_prompt(
            dna,
            features.estimated_bpm,
            reference_lyrics,
        ),
        negative_prompt=generate_audio_negative_prompt(dna),
    )
    report(100, "complete", estimated_seconds)
    return result


def reanalyze_with_accurate_lyrics(
    result: UploadedAudioAnalysis,
    accurate_lyrics: str,
) -> UploadedAudioAnalysis:
    """Rebuild lyric-derived outputs without decoding or transcribing the audio again."""
    reference_lyrics = accurate_lyrics.strip()
    if not reference_lyrics:
        raise ValueError("Accurate lyrics cannot be empty.")
    dna = create_music_dna_from_audio(result.features, has_lyrics=True)
    return replace(
        result,
        dna=dna,
        reference_lyrics=reference_lyrics,
        lyric_source="accurate_upload",
        lyric_versions=generate_five_lyric_versions(reference_lyrics),
        suno_prompt=generate_audio_suno_prompt(
            dna,
            result.features.estimated_bpm,
            reference_lyrics,
        ),
        negative_prompt=generate_audio_negative_prompt(dna),
    )
