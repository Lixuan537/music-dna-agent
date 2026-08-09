"""Generate Suno prompts and Chinese lyric directions from Music DNA."""

from __future__ import annotations

from dataclasses import dataclass

from music_dna_agent.analyzer import AnalysisContext, MusicDNA, SongReference

REQUIRED_PROMPT_FIELDS = (
    "Style:",
    "Tempo:",
    "Vocal:",
    "Instrumentation:",
    "Mood:",
    "Arrangement:",
    "Dynamics:",
    "Production:",
)


@dataclass(frozen=True)
class LyricsDirection:
    """Chinese pop lyric directions without pretending to be a finished lyric."""

    verse: str
    chorus: str
    bridge: str


@dataclass(frozen=True)
class CreativePackage:
    """Creation outputs derived deterministically from one DNA result."""

    suno_prompt: str
    lyrics: LyricsDirection


@dataclass(frozen=True)
class PromptQualityReport:
    """Explain whether a Suno style prompt is complete enough to be useful."""

    score: int
    missing_fields: tuple[str, ...]
    warnings: tuple[str, ...]


def _tempo_direction(dna: MusicDNA) -> str:
    """Choose a creative target range without pretending it was measured."""
    text = f"{dna.genre} {dna.emotion}".lower()
    if any(word in text for word in ("electronic", "energetic", "kinetic", "rock")):
        return "up-tempo, approximately 118-128 BPM"
    if any(word in text for word in ("peaceful", "nostalgic", "tender", "bittersweet")):
        return "slow to mid-tempo, approximately 76-88 BPM"
    return "mid-tempo, approximately 92-108 BPM"


def _production_direction(dna: MusicDNA) -> tuple[str, str]:
    """Return dynamics and production guidance derived from the selected DNA."""
    text = f"{dna.genre} {dna.instrument}".lower()
    if "electronic" in text or "synth" in text:
        return (
            "controlled verse energy, rising pre-chorus, wide and impactful chorus",
            "clean modern pop production, punchy low end, crisp transients, wide chorus",
        )
    if "rock" in text or "electric guitar" in text:
        return (
            "restrained opening, steady verse lift, explosive final chorus",
            "organic live-band production, defined guitars, centered vocal, natural drum impact",
        )
    return (
        "intimate verses, gradual emotional lift, fuller final chorus, gentle resolved outro",
        "warm organic production, clear lead vocal, natural room depth, balanced stereo image",
    )


def evaluate_suno_prompt(prompt: str) -> PromptQualityReport:
    """Score field completeness and common copy-to-Suno mistakes."""
    missing = tuple(field for field in REQUIRED_PROMPT_FIELDS if field not in prompt)
    warnings: list[str] = []
    if "Negative:" in prompt:
        warnings.append("Negative items must stay in the separate Negative Prompt box.")
    if len(prompt.split()) < 45:
        warnings.append("Prompt may be too vague; add production and arrangement detail.")
    score = max(0, 100 - len(missing) * 10 - len(warnings) * 10)
    return PromptQualityReport(score=score, missing_fields=missing, warnings=tuple(warnings))


def generate_suno_prompt(dna: MusicDNA) -> str:
    """Build a detailed, editable Suno style prompt from structured DNA."""
    dynamics, production = _production_direction(dna)
    return "\n".join(
        [
            f"Style: {dna.genre}",
            f"Tempo: {_tempo_direction(dna)}",
            f"Vocal: {dna.vocal}",
            f"Instrumentation: {dna.instrument}",
            f"Mood: {dna.emotion}",
            f"Arrangement: {dna.structure}",
            f"Dynamics: {dynamics}",
            f"Production: {production}",
        ]
    )


def generate_audio_suno_prompt(dna: MusicDNA, bpm: float, transcript: str) -> str:
    """Build a copy-ready Suno prompt from uploaded-audio analysis."""
    dynamics, production = _production_direction(dna)
    lyric_note = "preserve the recognized Mandarin lyric theme" if transcript else "instrumental"
    return "\n".join(
        [
            f"Style: {dna.genre}",
            f"Tempo: {bpm:.0f} BPM",
            f"Vocal: {dna.vocal}",
            f"Instrumentation: {dna.instrument}",
            f"Mood: {dna.emotion}",
            f"Arrangement: {dna.structure}",
            f"Dynamics: {dynamics}",
            f"Production: {production}",
            f"Lyrics: {lyric_note}",
        ]
    )


def generate_audio_negative_prompt(dna: MusicDNA) -> str:
    """Build a separate negative prompt so it is not pasted into Suno Styles."""
    return (
        f"{dna.negative_elements}; no muddy mix, no harsh clipping, "
        "no unwanted genre shift"
    )


def generate_lyrics_direction(
    song: SongReference,
    dna: MusicDNA,
    context: AnalysisContext,
) -> LyricsDirection:
    """Build Verse, Chorus and Bridge writing directions for Chinese pop."""
    theme = context.theme.strip() or song.name
    return LyricsDirection(
        verse=(
            f"主歌 Verse：从具体场景切入“{theme}”，使用可看见、可触摸的生活细节，"
            "句子保持自然口语感，先讲述人物和当下处境。"
        ),
        chorus=(
            f"副歌 Chorus：集中表达歌曲《{song.name}》最重要的一句话，"
            f"强化“{dna.emotion}”的情绪，设计一句容易重复和记住的核心句。"
        ),
        bridge=(
            "桥段 Bridge：转换观察角度或时间线，让情绪短暂收紧，再用新的理解"
            "推动最后一次副歌，比前文更坚定但避免突然喊口号。"
        ),
    )


def generate_creative_package(
    song: SongReference,
    dna: MusicDNA,
    context: AnalysisContext,
) -> CreativePackage:
    """Generate all phase-three creative outputs for one song."""
    return CreativePackage(
        suno_prompt=generate_suno_prompt(dna),
        lyrics=generate_lyrics_direction(song, dna, context),
    )
