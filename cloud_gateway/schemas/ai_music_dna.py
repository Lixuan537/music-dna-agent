"""Provider-neutral music understanding schema."""

from __future__ import annotations

# Pydantic evaluates annotations on Python 3.9, where PEP 604 unions are unsupported.
# ruff: noqa: UP007, UP045
from typing import Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

Status = Literal["known", "probable", "unknown"]
Confidence = Literal["low", "medium", "high"]


def _legacy_unknown() -> InferredValue:
    return InferredValue(value=None, status="unknown", source="legacy_result")


class InferredValue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: Optional[Union[str, float, list[str]]]
    status: Status
    confidence: Optional[Confidence] = None
    evidence: list[str] = Field(default_factory=list)
    source: str


class SongSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    section_type: str
    approximate_start: Optional[float] = None
    approximate_end: Optional[float] = None
    energy: Optional[str] = None
    instrumentation_change: Optional[str] = None
    vocal_role: Optional[str] = None
    confidence: Optional[Confidence] = None
    evidence: list[str] = Field(default_factory=list)


class InstrumentObservation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    role: str
    prominence: Literal["core", "supporting", "background", "unknown"]
    character: Literal["acoustic", "electronic", "hybrid", "unknown"]
    status: Status
    confidence: Optional[Confidence] = None
    evidence: list[str] = Field(default_factory=list)


class VocalObservation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vocal_present: Status
    gender_presentation: InferredValue
    vocal_register: InferredValue
    timbre: InferredValue
    delivery: InferredValue
    articulation: InferredValue
    breathiness: InferredValue
    intensity: InferredValue
    layering: InferredValue
    backing_vocal: InferredValue
    melodic_behavior: InferredValue


class AIMusicDNA(BaseModel):
    model_config = ConfigDict(extra="forbid")

    genre: InferredValue
    cultural_regional_influence: InferredValue = Field(default_factory=_legacy_unknown)
    tempo: InferredValue
    groove: InferredValue
    vocal: InferredValue
    instrumentation: InferredValue
    instrument_details: list[InstrumentObservation] = Field(default_factory=list)
    mood: InferredValue
    atmosphere: InferredValue = Field(default_factory=_legacy_unknown)
    arrangement: InferredValue
    dynamics: InferredValue
    production: InferredValue
    hook: InferredValue = Field(default_factory=_legacy_unknown)
    vocal_details: Optional[VocalObservation] = None
    sections: list[SongSection]
    is_fake: bool = False
    provider: str
    model: str
