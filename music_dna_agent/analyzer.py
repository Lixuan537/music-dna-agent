"""Deterministic local music DNA analysis rules."""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class SongReference:
    """A song supplied as a creative reference."""

    name: str
    style: str = ""
    source_type: str = "manual"
    file_format: str = ""
    file_size_bytes: int = 0


@dataclass(frozen=True)
class AnalysisContext:
    """Creative goals shared by all songs in one batch."""

    target_age: str
    usage: str
    theme: str


@dataclass(frozen=True)
class MusicDNA:
    """Structured output required by the V0.1 specification."""

    genre: str
    emotion: str
    vocal: str
    instrument: str
    structure: str
    audience: str
    negative_elements: str

    def to_dict(self) -> dict[str, str]:
        """Return a serializable representation for UI and later persistence."""
        return asdict(self)


RURAL_KEYWORDS = (
    "村",
    "故乡",
    "家乡",
    "田野",
    "乡村",
    "village",
    "country",
    "hometown",
    "rural",
)
ROCK_KEYWORDS = ("摇滚", "rock", "乐队", "band")
ELECTRONIC_KEYWORDS = ("电子", "electronic", "edm", "舞曲", "dance")
RNB_KEYWORDS = ("r&b", "rnb", "灵魂", "soul")


def _contains_any(text: str, keywords: tuple[str, ...]) -> bool:
    return any(keyword in text for keyword in keywords)


def analyze_song(song: SongReference, context: AnalysisContext) -> MusicDNA:
    """Analyze one song using transparent, deterministic local rules."""
    normalized_name = song.name.strip()
    if not normalized_name:
        raise ValueError("Song name cannot be empty.")

    normalized_style = song.style.strip()
    combined_text = (
        f"{normalized_name} {normalized_style} {song.file_format} {context.theme}"
    ).lower()

    if _contains_any(combined_text, RURAL_KEYWORDS):
        return MusicDNA(
            genre="Chinese folk-pop with acoustic countryside colors",
            emotion="Warm, nostalgic, peaceful and sincere",
            vocal="Intimate warm lead vocal with natural storytelling",
            instrument="Acoustic guitar, bamboo flute, soft piano, light strings and brushed drums",
            structure=(
                "Intro - Verse - Pre-Chorus - Chorus - Verse - Chorus - Bridge - "
                "Final Chorus - Outro"
            ),
            audience=f"{context.target_age}; listeners who value home, memory and simple life",
            negative_elements=(
                "Avoid heavy EDM drops, aggressive distortion, dense synth layers and cold vocals"
            ),
        )

    if _contains_any(combined_text, ROCK_KEYWORDS):
        return MusicDNA(
            genre="Mandarin pop-rock",
            emotion="Determined, uplifting and energetic",
            vocal="Expressive lead vocal with controlled grit",
            instrument="Electric guitar, bass, live drums and supporting piano",
            structure=(
                "Intro - Verse - Pre-Chorus - Chorus - Verse - Chorus - Bridge - Final Chorus"
            ),
            audience=f"{context.target_age}; listeners drawn to live-band energy",
            negative_elements="Avoid muddy guitars, excessive screaming and over-compressed drums",
        )

    if _contains_any(combined_text, ELECTRONIC_KEYWORDS):
        return MusicDNA(
            genre="Modern electronic Mandarin pop",
            emotion="Bright, confident and kinetic",
            vocal="Clean modern pop vocal with rhythmic phrasing",
            instrument="Synth bass, electronic drums, bright pads and rhythmic plucks",
            structure=(
                "Intro - Verse - Build - Chorus - Verse - Build - Chorus - Bridge - Final Chorus"
            ),
            audience=f"{context.target_age}; digital pop and short-video audiences",
            negative_elements=(
                "Avoid harsh high frequencies, generic festival drops and overcrowded layers"
            ),
        )

    if _contains_any(combined_text, RNB_KEYWORDS):
        return MusicDNA(
            genre="Contemporary Mandarin R&B pop",
            emotion="Tender, intimate and slightly bittersweet",
            vocal="Breathy soulful vocal with restrained runs",
            instrument="Electric piano, warm bass, soft drums and atmospheric pads",
            structure=(
                "Intro - Verse - Pre-Chorus - Chorus - Verse - Chorus - Bridge - "
                "Final Chorus - Outro"
            ),
            audience=f"{context.target_age}; urban listeners who enjoy emotional grooves",
            negative_elements=(
                "Avoid excessive vocal runs, hard rock guitars and overly busy percussion"
            ),
        )

    genre = normalized_style or "Contemporary Mandarin pop"
    theme = context.theme.strip() or "personal growth and everyday emotion"
    return MusicDNA(
        genre=genre,
        emotion=f"Warm, relatable and reflective; centered on {theme}",
        vocal="Clear emotional lead vocal with natural Mandarin phrasing",
        instrument="Piano, acoustic guitar, soft bass, restrained drums and light strings",
        structure=(
            "Intro - Verse - Pre-Chorus - Chorus - Verse - Chorus - Bridge - "
            "Final Chorus - Outro"
        ),
        audience=f"{context.target_age}; mainstream Mandarin pop listeners",
        negative_elements=(
            "Avoid excessive effects, unclear diction, abrupt transitions and crowded arrangement"
        ),
    )


def analyze_songs(
    songs: list[SongReference],
    context: AnalysisContext,
) -> list[MusicDNA]:
    """Analyze a batch of reference songs while preserving their order."""
    if not songs:
        raise ValueError("At least one song is required.")
    return [analyze_song(song, context) for song in songs]
