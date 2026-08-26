"""Audio-provider input and normalized usage/result boundaries."""

from __future__ import annotations

# Pydantic evaluates annotations on Python 3.9, where ``X | None`` is unsupported.
# ruff: noqa: UP045
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, ConfigDict

from cloud_gateway.schemas.ai_music_dna import AIMusicDNA
from cloud_gateway.schemas.lyric_dna import LyricDNA


@dataclass(frozen=True)
class AudioProviderInput:
    audio_hash: str
    duration_seconds: Optional[float]
    file_path: Optional[Path] = None
    file_name: str = ""
    mime_type: str = "application/octet-stream"
    reference_lyrics: str = ""
    local_estimated_bpm: Optional[float] = None


class ProviderUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    audio_duration_seconds: Optional[float] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    request_id: Optional[str] = None
    provider: Optional[str] = None
    model: str
    latency_ms: Optional[int] = None
    estimated_cost: None = None


class AudioUnderstandingResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    music_dna: AIMusicDNA
    lyric_dna: LyricDNA
    usage: ProviderUsage
