"""Provider-neutral lyric analysis schema."""

from __future__ import annotations

# Pydantic evaluates annotations on Python 3.9, where ``X | None`` is unsupported.
# ruff: noqa: UP045
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from cloud_gateway.schemas.ai_music_dna import Confidence


class LyricDNA(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language: str
    source: str
    structure: list[str]
    line_design: str
    rhyme: str
    parallelism: str
    hook: str
    emotional_arc: str
    confidence: Optional[Confidence] = None
    evidence: list[str] = Field(default_factory=list)
    is_fake: bool = False
