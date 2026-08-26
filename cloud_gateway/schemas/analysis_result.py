"""Complete deep-analysis result returned to desktop clients."""

from __future__ import annotations

# Pydantic evaluates annotations on Python 3.9, where ``X | None`` is unsupported.
# ruff: noqa: UP045
import re
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from cloud_gateway.resolver import ResolvedMusicDNA
from cloud_gateway.schemas.ai_music_dna import AIMusicDNA
from cloud_gateway.schemas.lyric_dna import LyricDNA
from cloud_gateway.schemas.provider_result import ProviderUsage

LyricVersionType = Literal[
    "reference_structure",
    "rhyme_parallelism",
    "natural_anti_ai",
    "hook_focus",
    "artistic",
]


class LyricSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    section_type: str = Field(min_length=1, max_length=80)
    order: int = Field(ge=1)
    lines: list[str] = Field(default_factory=list)
    optional_function: Optional[str] = Field(default=None, max_length=300)


class FullLyricVersion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version_type: LyricVersionType
    title: str
    creative_direction: str
    structure_summary: list[str]
    sections: list[LyricSection]

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_lyrics(cls, value: object) -> object:
        if not isinstance(value, dict) or "lyrics" not in value or "sections" in value:
            return value
        legacy = dict(value)
        lyrics = str(legacy.pop("lyrics"))
        matches = list(re.finditer(r"^\[([^\]]+)\]\s*$", lyrics, flags=re.MULTILINE))
        sections = []
        for index, match in enumerate(matches, start=1):
            end = matches[index].start() if index < len(matches) else len(lyrics)
            lines = [
                line.strip() for line in lyrics[match.end() : end].splitlines() if line.strip()
            ]
            sections.append(
                {
                    "section_type": match.group(1).strip(),
                    "order": index,
                    "lines": lines,
                }
            )
        legacy_types = {
            "Reference Structure": "reference_structure",
            "Rhyme Focus": "rhyme_parallelism",
            "Natural Chinese": "natural_anti_ai",
            "Hook Focus": "hook_focus",
            "Artistic": "artistic",
        }
        legacy["version_type"] = legacy_types.get(
            str(legacy.get("version_type")), legacy.get("version_type")
        )
        legacy["sections"] = sections
        legacy["structure_summary"] = [item["section_type"] for item in sections]
        return legacy

    def render_lyrics(self) -> str:
        blocks = []
        for section in sorted(self.sections, key=lambda item: item.order):
            block = f"[{section.section_type}]"
            if section.lines:
                block += "\n" + "\n".join(section.lines)
            blocks.append(block)
        return "\n\n".join(blocks)


class DeepAnalysisResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    music_dna: AIMusicDNA
    lyric_dna: LyricDNA
    suno_prompt: str
    lyric_versions: list[FullLyricVersion] = Field(default_factory=list)
    is_fake: bool
    resolved_music_dna: Optional[ResolvedMusicDNA] = None
    chinese_reference: str = ""
    usage: Optional[ProviderUsage] = None
