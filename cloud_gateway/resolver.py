"""Conservative reconciliation of local measured facts and AI inference."""

from __future__ import annotations

# Pydantic evaluates annotations on Python 3.9, where ``X | None`` is unsupported.
# ruff: noqa: UP045
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict

from cloud_gateway.schemas.ai_music_dna import AIMusicDNA


class TempoResolution(BaseModel):
    model_config = ConfigDict(extra="forbid")

    local_estimated_bpm: Optional[float] = None
    ai_estimated_bpm: Optional[float] = None
    resolved_bpm: Optional[float] = None
    relationship: Literal[
        "compatible",
        "possible_double_time",
        "possible_half_time",
        "conflict",
        "ai_only",
        "local_only",
        "unknown",
    ]


class ResolvedMusicDNA(BaseModel):
    model_config = ConfigDict(extra="forbid")

    music_dna: AIMusicDNA
    tempo: TempoResolution


def _numeric_tempo(value: object) -> Optional[float]:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def resolve_music_dna(
    local_estimated_bpm: Optional[float], music_dna: AIMusicDNA
) -> ResolvedMusicDNA:
    ai_bpm = _numeric_tempo(music_dna.tempo.value)
    if local_estimated_bpm and ai_bpm:
        ratio = ai_bpm / local_estimated_bpm
        if abs(ai_bpm - local_estimated_bpm) <= max(3.0, local_estimated_bpm * 0.05):
            relationship = "compatible"
            resolved = round((ai_bpm + local_estimated_bpm) / 2, 1)
        elif 1.9 <= ratio <= 2.1:
            relationship, resolved = "possible_double_time", local_estimated_bpm
        elif 0.475 <= ratio <= 0.525:
            relationship, resolved = "possible_half_time", local_estimated_bpm
        else:
            relationship, resolved = "conflict", None
    elif ai_bpm:
        relationship, resolved = "ai_only", ai_bpm
    elif local_estimated_bpm:
        relationship, resolved = "local_only", local_estimated_bpm
    else:
        relationship, resolved = "unknown", None
    return ResolvedMusicDNA(
        music_dna=music_dna,
        tempo=TempoResolution(
            local_estimated_bpm=local_estimated_bpm,
            ai_estimated_bpm=ai_bpm,
            resolved_bpm=resolved,
            relationship=relationship,
        ),
    )
