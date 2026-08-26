"""Normalized text-generation inputs and provider results."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict

from cloud_gateway.resolver import ResolvedMusicDNA
from cloud_gateway.schemas.ai_music_dna import AIMusicDNA
from cloud_gateway.schemas.analysis_result import FullLyricVersion
from cloud_gateway.schemas.lyric_dna import LyricDNA
from cloud_gateway.schemas.provider_result import ProviderUsage


@dataclass(frozen=True)
class LyricGenerationInput:
    music_dna: AIMusicDNA
    resolved_music_dna: ResolvedMusicDNA
    lyric_dna: LyricDNA
    professional_prompt: str
    target_structure: list[str]
    reference_lyrics: str = ""
    theme: str = ""
    language: str = "zh"


class LyricGenerationProviderResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lyrics: list[FullLyricVersion]
    usage: ProviderUsage
