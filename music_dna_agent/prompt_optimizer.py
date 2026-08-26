"""Provider-neutral AI optimization for existing Suno prompts."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from typing import Literal

from music_dna_agent.ai_provider import AIProviderConfig, AIUsage, generate_text
from music_dna_agent.prompt_quality import PromptQualityAnalysis, analyze_prompt_quality

PromptSourceType = Literal["original_music", "analyzed_music"]

MAX_OPTIMIZED_PROMPT_LENGTH = 1_500
MAX_EXPLANATION_LENGTH = 2_000
MAX_CHANGE_LENGTH = 300
MAX_CHANGES = 8
REQUIRED_RESULT_FIELDS = frozenset({"optimized_prompt_en", "explanation_zh", "changes"})
LYRIC_SECTION_PATTERN = re.compile(
    r"\[(?:verse|chorus|bridge|pre[-\s]?chorus|outro|lyrics?)\]|"
    r"(?:^|\n)\s*(?:verse|chorus|bridge|lyrics?)\s*[:：]",
    flags=re.IGNORECASE,
)
NEGATIVE_OUTPUT_PATTERN = re.compile(
    r"(?:negative[ _-]?prompt|(?:^|[\n,;])\s*(?:negative|exclude)\s*[:：])",
    flags=re.IGNORECASE,
)
NEGATIVE_INPUT_PATTERN = re.compile(
    r"(?:^|[\n;,])\s*(?:negative(?:\s+prompt)?|exclude)\s*[:：].*$",
    flags=re.IGNORECASE | re.MULTILINE,
)
CJK_PATTERN = re.compile(r"[\u3400-\u9fff]")
LATIN_PATTERN = re.compile(r"[A-Za-z]")


class PromptOptimizationError(RuntimeError):
    """Prompt optimization failed without exposing credentials or raw provider output."""


@dataclass(frozen=True)
class PromptOptimizationContext:
    """Only the musical context required to improve an existing Suno prompt."""

    source_type: PromptSourceType
    original_prompt: str
    quality_analysis: PromptQualityAnalysis
    reference_style: str = ""
    theme: str = ""
    target_age: str = ""
    usage: str = ""
    song_name: str = ""
    genre: str = ""
    emotion: str = ""
    vocal: str = ""
    instrumentation: str = ""
    arrangement: str = ""
    estimated_bpm: float | None = None

    def __post_init__(self) -> None:
        if self.source_type not in {"original_music", "analyzed_music"}:
            raise ValueError("Unsupported prompt optimization source type.")
        if not isinstance(self.original_prompt, str) or not self.original_prompt.strip():
            raise ValueError("The original Suno prompt cannot be empty.")
        if not isinstance(self.quality_analysis, PromptQualityAnalysis):
            raise TypeError("A PromptQualityAnalysis is required.")
        if self.estimated_bpm is not None and (
            isinstance(self.estimated_bpm, bool)
            or not isinstance(self.estimated_bpm, (int, float))
            or self.estimated_bpm <= 0
        ):
            raise ValueError("Estimated BPM must be a positive number when supplied.")


@dataclass(frozen=True)
class PromptOptimizationResult:
    """Validated AI output plus provider-neutral token usage."""

    optimized_prompt_en: str
    explanation_zh: str
    changes: tuple[str, ...]
    usage: AIUsage | None = None


def _strip_negative_input(prompt: str) -> str:
    return NEGATIVE_INPUT_PATTERN.sub("", prompt).strip(" \t\n,;")


def _quality_payload(analysis: PromptQualityAnalysis) -> dict[str, object]:
    recognized = {
        name: list(values)
        for name, values in asdict(analysis.recognized).items()
        if values
    }
    return {
        "recognized": recognized,
        "suggestions": list(analysis.suggestions),
        "warnings": list(analysis.warnings),
    }


def _musical_context_payload(context: PromptOptimizationContext) -> dict[str, object]:
    if context.source_type == "original_music":
        values: dict[str, object] = {
            "reference_style": context.reference_style.strip(),
            "theme": context.theme.strip(),
            "target_age": context.target_age.strip(),
            "usage": context.usage.strip(),
            "song_name": context.song_name.strip(),
        }
    else:
        values = {
            "genre": context.genre.strip(),
            "emotion": context.emotion.strip(),
            "vocal": context.vocal.strip(),
            "instrumentation": context.instrumentation.strip(),
            "arrangement": context.arrangement.strip(),
            "estimated_bpm": context.estimated_bpm,
        }
    return {name: value for name, value in values.items() if value not in {"", None}}


def build_prompt_optimization_instruction(context: PromptOptimizationContext) -> str:
    """Compile the minimum allowed musical context into one provider request."""
    if LYRIC_SECTION_PATTERN.search(context.original_prompt):
        raise PromptOptimizationError("The source prompt appears to contain lyrics.")
    sanitized_prompt = _strip_negative_input(context.original_prompt)
    if not sanitized_prompt:
        raise PromptOptimizationError("The source prompt has no optimizable music content.")
    payload = {
        "source_type": context.source_type,
        "original_prompt": sanitized_prompt,
        "quality_analysis": _quality_payload(context.quality_analysis),
        "musical_context": _musical_context_payload(context),
    }
    context_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return f"""
You are refining an existing Suno music prompt, not creating a different song.

Rules:
1. Preserve the original creative direction, core genre, theme, audience, and usage.
2. Preserve information already recognized in the source instead of replacing it arbitrarily.
3. Prioritize the weak areas listed in quality_analysis.suggestions.
4. Convert a non-English theme into concise musical language; do not copy it mechanically.
5. Return a concise English Suno prompt, not a long article.
6. Do not write lyrics or lyric section content.
7. Do not produce exclusion instructions or alter the separate exclusion prompt.
8. Do not invent a new theme merely to make the prompt sound more elaborate.
9. Obtain all three requested outputs in this single response.

Allowed input data:
{context_json}

Return valid JSON only, with exactly this shape:
{{
  "optimized_prompt_en": "concise English prompt for Suno",
  "explanation_zh": "concise Chinese explanation of the musical direction",
  "changes": ["concise Chinese change", "another concise Chinese change"]
}}
""".strip()


def _clean_json_response(text: str) -> str:
    cleaned = text.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*\n?(.*?)\n?```", cleaned, flags=re.I | re.S)
    return fenced.group(1).strip() if fenced else cleaned


def _required_text(payload: dict[str, object], field_name: str) -> str:
    value = payload.get(field_name)
    if not isinstance(value, str) or not value.strip():
        raise PromptOptimizationError("The AI optimization response is incomplete.")
    return value.strip()


def _validate_optimized_prompt(prompt: str) -> None:
    if len(prompt) > MAX_OPTIMIZED_PROMPT_LENGTH:
        raise PromptOptimizationError("The optimized prompt is too long.")
    if CJK_PATTERN.search(prompt) or not LATIN_PATTERN.search(prompt):
        raise PromptOptimizationError("The optimized prompt must be in English.")
    if LYRIC_SECTION_PATTERN.search(prompt):
        raise PromptOptimizationError("The optimized prompt must not contain lyrics.")
    if NEGATIVE_OUTPUT_PATTERN.search(prompt):
        raise PromptOptimizationError("The optimized prompt must not contain exclusion content.")
    if not analyze_prompt_quality(prompt).recognized.has_core_information():
        raise PromptOptimizationError("The optimized prompt lacks recognizable musical direction.")


def parse_prompt_optimization_result(
    text: str,
    usage: AIUsage | None = None,
) -> PromptOptimizationResult:
    """Parse and validate one provider response without exposing invalid raw content."""
    if not isinstance(text, str) or not text.strip():
        raise PromptOptimizationError("The AI optimization response was empty.")
    try:
        payload = json.loads(_clean_json_response(text))
    except (json.JSONDecodeError, TypeError):
        raise PromptOptimizationError("The AI optimization response was not valid JSON.") from None
    if not isinstance(payload, dict) or set(payload) != REQUIRED_RESULT_FIELDS:
        raise PromptOptimizationError("The AI optimization response has an invalid structure.")

    optimized_prompt = _required_text(payload, "optimized_prompt_en")
    explanation = _required_text(payload, "explanation_zh")
    changes_value = payload.get("changes")
    if not isinstance(changes_value, list) or not 1 <= len(changes_value) <= MAX_CHANGES:
        raise PromptOptimizationError("The AI optimization changes are invalid.")
    if not all(isinstance(change, str) and change.strip() for change in changes_value):
        raise PromptOptimizationError("The AI optimization changes are invalid.")
    changes = tuple(change.strip() for change in changes_value)
    if any(len(change) > MAX_CHANGE_LENGTH for change in changes):
        raise PromptOptimizationError("An AI optimization change is too long.")
    if len(explanation) > MAX_EXPLANATION_LENGTH or not CJK_PATTERN.search(explanation):
        raise PromptOptimizationError("The Chinese explanation is invalid.")
    _validate_optimized_prompt(optimized_prompt)
    return PromptOptimizationResult(
        optimized_prompt_en=optimized_prompt,
        explanation_zh=explanation,
        changes=changes,
        usage=usage,
    )


def optimize_prompt(
    config: AIProviderConfig,
    context: PromptOptimizationContext,
) -> PromptOptimizationResult:
    """Perform exactly one provider request and validate all outputs locally."""
    instruction = build_prompt_optimization_instruction(context)
    try:
        response = generate_text(config, instruction)
    except Exception:
        raise PromptOptimizationError("The AI prompt optimization request failed.") from None
    return parse_prompt_optimization_result(response.text, response.usage)
