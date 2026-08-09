"""Offline lyrics transcription backed by faster-whisper."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

import numpy as np
from faster_whisper import WhisperModel

from music_dna_agent.database import get_user_data_directory


@dataclass(frozen=True)
class LyricsTranscript:
    """Recognized lyric text and language metadata."""

    text: str
    language: str
    language_probability: float


class SegmentLike(Protocol):
    text: str


@lru_cache(maxsize=2)
def get_whisper_model(model_size: str) -> WhisperModel:
    """Load and cache a CPU model in the application's local model directory."""
    model_directory = get_user_data_directory() / "models"
    model_directory.mkdir(parents=True, exist_ok=True)
    return WhisperModel(
        model_size,
        device="cpu",
        compute_type="int8",
        download_root=str(model_directory),
    )


def transcribe_waveform(
    waveform: np.ndarray,
    model_size: str | None = None,
) -> LyricsTranscript:
    """Transcribe a 16 kHz mono waveform locally; singing accuracy may vary."""
    selected_model = model_size or os.environ.get("MUSIC_DNA_WHISPER_MODEL", "small")
    model = get_whisper_model(selected_model)
    segments, info = model.transcribe(
        waveform,
        language=os.environ.get("MUSIC_DNA_LYRIC_LANGUAGE", "zh"),
        beam_size=8,
        vad_filter=False,
        condition_on_previous_text=True,
        initial_prompt="以下是中文歌曲歌词，请保持上下句连贯并保留重复的副歌。",
    )
    text = " ".join(segment.text.strip() for segment in segments if segment.text.strip()).strip()
    return LyricsTranscript(
        text=text,
        language=info.language or "unknown",
        language_probability=round(float(info.language_probability or 0.0), 3),
    )
