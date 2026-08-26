"""Deterministic fake provider. It never reads or uploads audio."""

from __future__ import annotations

from cloud_gateway.schemas import (
    AIMusicDNA,
    AudioProviderInput,
    AudioUnderstandingResult,
    InferredValue,
    LyricDNA,
    ProviderUsage,
    SongSection,
)


class FakeAudioUnderstandingProvider:
    name = "fake_audio"
    model = "fake-audio-v1"

    def __init__(self) -> None:
        self.call_count = 0

    def analyze(self, provider_input: AudioProviderInput) -> AudioUnderstandingResult:
        self.call_count += 1

        def fake(value: str | float | list[str]) -> InferredValue:
            return InferredValue(
                value=value,
                status="probable",
                confidence="medium",
                evidence=["Deterministic development fixture"],
                source="fake_fixture",
            )

        section_names = [
            "Intro",
            "Verse 1",
            "Pre-Chorus",
            "Chorus",
            "Verse 2",
            "Pre-Chorus",
            "Chorus",
            "Bridge",
            "Final Chorus",
            "Outro",
        ]
        sections = [
            SongSection(
                section_type=name,
                energy="test progression",
                confidence="medium",
                evidence=["Fake fixture section"],
            )
            for name in section_names
        ]
        dna = AIMusicDNA(
            genre=fake(["Mandopop", "Indie Pop"]),
            cultural_regional_influence=fake(
                ["subtle regional Chinese folk color", "communal festive character"]
            ),
            tempo=fake(82.0),
            groove=fake("laid-back"),
            vocal=fake(["warm", "restrained", "male-presenting"]),
            instrumentation=fake(["electric guitar", "bass", "restrained drums", "electric piano"]),
            instrument_details=[],
            mood=fake(["nostalgic", "intimate", "relaxed"]),
            atmosphere=fake(["intimate", "warm", "late-night"]),
            arrangement=fake("sparse verses with gradual layering and controlled chorus lift"),
            dynamics=fake("controlled chorus lift"),
            production=fake(["warm", "slightly vintage", "moderate room ambience"]),
            hook=fake("repeated vocal title hook"),
            sections=sections,
            is_fake=True,
            provider=self.name,
            model=self.model,
        )
        lyric = LyricDNA(
            language="zh",
            source="fake_fixture",
            structure=section_names,
            line_design="short conversational lines",
            rhyme="light end rhyme",
            parallelism="selective",
            hook="灯亮着，路还长",
            emotional_arc="restraint to acceptance",
            confidence="medium",
            evidence=["Deterministic development fixture"],
            is_fake=True,
        )
        return AudioUnderstandingResult(
            music_dna=dna,
            lyric_dna=lyric,
            usage=ProviderUsage(
                audio_duration_seconds=provider_input.duration_seconds,
                model=self.model,
                latency_ms=0,
            ),
        )
