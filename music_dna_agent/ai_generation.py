"""Optional OpenAI-backed original music generation."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Protocol

from music_dna_agent.analyzer import AnalysisContext, SongReference


@dataclass(frozen=True)
class AILyricDraft:
    title: str
    lyrics: str


@dataclass(frozen=True)
class AIOriginalResult:
    suno_prompt: str
    negative_prompt: str
    lyrics: list[AILyricDraft]


class ResponsesLike(Protocol):
    output_text: str


def _create_client(api_key: str):
    """Import the optional online SDK only when the user actually supplies a key."""
    from openai import OpenAI

    return OpenAI(api_key=api_key)


def _parse_result(output_text: str) -> AIOriginalResult:
    cleaned = output_text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1].rsplit("```", 1)[0]
    payload = json.loads(cleaned)
    lyrics = [
        AILyricDraft(title=item["title"], lyrics=item["lyrics"])
        for item in payload["lyrics"]
    ]
    if len(lyrics) != 2:
        raise ValueError("AI must return exactly two lyric drafts.")
    return AIOriginalResult(
        suno_prompt=payload["suno_prompt"],
        negative_prompt=payload["negative_prompt"],
        lyrics=lyrics,
    )


def generate_original_with_ai(
    api_key: str,
    model: str,
    song: SongReference,
    context: AnalysisContext,
    previous_lyrics: list[AILyricDraft] | None = None,
) -> AIOriginalResult:
    """Generate a Suno prompt, negative prompt, and exactly two complete lyrics."""
    if not api_key.strip():
        raise ValueError("OpenAI API Key is required.")
    previous_note = ""
    if previous_lyrics:
        previous_titles = ", ".join(draft.title for draft in previous_lyrics)
        previous_note = (
            "Create two clearly different drafts from the previous set: "
            f"{previous_titles}."
        )
    prompt = f"""
You are a professional Mandarin pop songwriter and Suno prompt designer.
Create an original song package from these requirements:
- Project: {song.name}
- Desired style: {song.style or 'Mandarin pop'}
- Theme: {context.theme or song.name}
- Target age: {context.target_age}
- Usage: {context.usage}

Return valid JSON only with this shape:
{{
  "suno_prompt": "English prompt containing Style, BPM, Vocal, Instrument, Mood, Structure",
  "negative_prompt": "English comma-separated forbidden elements for Suno",
  "lyrics": [
    {{"title": "Chinese title", "lyrics": "Complete lyric with Verse, Chorus, Bridge"}},
    {{"title": "Chinese title", "lyrics": "A clearly different complete Chinese lyric"}}
  ]
}}
Write singable, concrete and emotionally coherent lyrics.
Avoid clichés, filler, imitation of existing songs,
artist names, copyrighted lyric lines, excessive slogans, and awkward translated Chinese.
{previous_note}
""".strip()
    client = _create_client(api_key)
    response: ResponsesLike = client.responses.create(
        model=model,
        reasoning={"effort": "medium"},
        input=prompt,
    )
    return _parse_result(response.output_text)
