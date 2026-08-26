"""Stable provider contracts used by the gateway orchestrator."""

from __future__ import annotations

from typing import Protocol

from cloud_gateway.schemas import (
    AudioProviderInput,
    AudioUnderstandingResult,
    LyricGenerationInput,
    LyricGenerationProviderResult,
)


class AudioUnderstandingProvider(Protocol):
    name: str
    model: str

    def analyze(self, provider_input: AudioProviderInput) -> AudioUnderstandingResult: ...


class TextGenerationProvider(Protocol):
    name: str
    model: str

    def generate_lyrics(
        self, generation_input: LyricGenerationInput
    ) -> LyricGenerationProviderResult: ...
