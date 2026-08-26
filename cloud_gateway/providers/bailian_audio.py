"""Real Bailian Qwen Omni audio-understanding provider."""

from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from openai import OpenAI
from pydantic import ValidationError

from cloud_gateway.providers.json_response import parse_json_object
from cloud_gateway.schemas import (
    AIMusicDNA,
    AudioProviderInput,
    AudioUnderstandingResult,
    LyricDNA,
    ProviderUsage,
)


@dataclass(frozen=True, repr=False)
class BailianAudioConfig:
    api_key: str
    base_url: str
    model: str = "qwen3.5-omni-plus"
    timeout_seconds: float = 180.0

    def __repr__(self) -> str:
        return (
            f"BailianAudioConfig(base_url={self.base_url!r}, model={self.model!r}, "
            "api_key=<redacted>)"
        )

    def validate(self) -> None:
        if not self.api_key.strip():
            raise ValueError("Bailian audio provider is not configured.")
        parsed = urlparse(self.base_url)
        host = (parsed.hostname or "").lower()
        if (
            parsed.scheme != "https"
            or not host.endswith(".cn-beijing.maas.aliyuncs.com")
            or parsed.path.rstrip("/") != "/compatible-mode/v1"
        ):
            raise ValueError("Bailian Base URL must be a Beijing workspace compatible endpoint.")
        if self.model not in {"qwen3.5-omni-plus", "qwen3.5-omni-flash"}:
            raise ValueError("Unsupported Bailian audio model.")


class BailianAudioError(Exception):
    def __init__(self, error_type: str, usage: ProviderUsage | None = None) -> None:
        super().__init__("Bailian audio analysis failed safely.")
        self.error_type = error_type
        self.usage = usage


def _usage_value(usage: Any, name: str) -> int | None:
    value = getattr(usage, name, None) if usage is not None else None
    return int(value) if isinstance(value, int) and value >= 0 else None


def _analysis_instruction(reference_lyrics: str) -> str:
    schema = {
        "music_dna": AIMusicDNA.model_json_schema(),
        "lyric_dna": LyricDNA.model_json_schema(),
    }
    lyrics_context = reference_lyrics.strip()
    lyrics_section = (
        "\nAccurate/reference lyrics supplied by the user (use only for structural analysis; "
        f"do not copy them into evidence):\n{lyrics_context}"
        if lyrics_context
        else "\nNo reliable reference lyrics were supplied. Do not invent lyric content."
    )
    return (
        "Act as a conservative music analysis engine, not a reviewer. Analyze the entire audio "
        "for music-generation guidance. Return exactly one JSON object with music_dna and "
        "lyric_dna matching the supplied JSON schemas. Do not guess to fill fields. Use unknown "
        "with null value and null confidence when evidence is insufficient. Confidence is only "
        "high, medium, low, or null; never output percentages. Separate emotional mood from sonic "
        "atmosphere. Identify only core audible instruments and give role, prominence, acoustic/"
        "electronic character, confidence, and short timestamp-based evidence. Analyze the actual "
        "song sections rather than forcing a fixed pop structure. Actively check for cultural or "
        "regional musical influence, including regional Chinese or ethnic folk character, local "
        "rhythmic patterns, traditional instrumental color, folk vocal inflection, festive "
        "communal "
        "character, ceremonial atmosphere, or a welcoming and hospitality feeling. Do not force a "
        "cultural or ethnic interpretation. When evidence is insufficient, set "
        "cultural_regional_influence to unknown. Never name a specific ethnic group or region "
        "unless "
        "strong audible evidence supports that level of specificity. "
        "Do not claim exact engineering "
        "settings, equipment, reverb times, mastering loudness, singer gender, age, timbre, or "
        "technique without audible evidence. Do not write prose outside JSON and do not reproduce "
        "lyrics. Set provider/model fields to placeholders; the server will replace them. JSON "
        f"schemas: {json.dumps(schema, ensure_ascii=False)}"
        f"{lyrics_section}"
    )


class BailianAudioUnderstandingProvider:
    name = "aliyun_bailian"

    def __init__(self, config: BailianAudioConfig, *, client: Any | None = None) -> None:
        config.validate()
        self.config = config
        self.model = config.model
        self._client = client or OpenAI(
            api_key=config.api_key,
            base_url=config.base_url,
            timeout=config.timeout_seconds,
        )

    def analyze(self, provider_input: AudioProviderInput) -> AudioUnderstandingResult:
        if not provider_input.file_path or not provider_input.file_path.is_file():
            raise BailianAudioError("INVALID_FILE")
        started = time.monotonic()
        data_url = f"data:{provider_input.mime_type};base64," + base64.b64encode(
            provider_input.file_path.read_bytes()
        ).decode("ascii")
        usage = ProviderUsage(
            audio_duration_seconds=provider_input.duration_seconds,
            model=self.model,
        )
        try:
            stream = self._client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "input_audio",
                                "input_audio": {
                                    "data": data_url,
                                    "format": provider_input.file_path.suffix.lstrip("."),
                                },
                            },
                            {
                                "type": "text",
                                "text": _analysis_instruction(provider_input.reference_lyrics),
                            },
                        ],
                    }
                ],
                modalities=["text"],
                stream=True,
                stream_options={"include_usage": True},
            )
            chunks: list[str] = []
            request_id = None
            final_usage = None
            for chunk in stream:
                request_id = request_id or getattr(chunk, "id", None)
                final_usage = getattr(chunk, "usage", None) or final_usage
                choices = getattr(chunk, "choices", None) or []
                if choices:
                    content = getattr(getattr(choices[0], "delta", None), "content", None)
                    if isinstance(content, str):
                        chunks.append(content)
            usage = ProviderUsage(
                audio_duration_seconds=provider_input.duration_seconds,
                input_tokens=_usage_value(final_usage, "prompt_tokens"),
                output_tokens=_usage_value(final_usage, "completion_tokens"),
                total_tokens=_usage_value(final_usage, "total_tokens"),
                request_id=request_id,
                model=self.model,
                latency_ms=int((time.monotonic() - started) * 1000),
            )
            raw = parse_json_object("".join(chunks))
            if not isinstance(raw, dict) or set(raw) != {"music_dna", "lyric_dna"}:
                raise ValueError("invalid top-level response")
            raw["music_dna"]["provider"] = self.name
            raw["music_dna"]["model"] = self.model
            raw["music_dna"]["is_fake"] = False
            raw["lyric_dna"]["is_fake"] = False
            return AudioUnderstandingResult(
                music_dna=AIMusicDNA.model_validate(raw["music_dna"]),
                lyric_dna=LyricDNA.model_validate(raw["lyric_dna"]),
                usage=usage,
            )
        except (json.JSONDecodeError, KeyError, TypeError, ValueError, ValidationError):
            raise BailianAudioError("AI_RESPONSE_INVALID", usage) from None
        except Exception as error:
            name = type(error).__name__.lower()
            error_type = (
                "AI_TIMEOUT"
                if "timeout" in name
                else "AI_AUTHENTICATION_FAILED"
                if "authentication" in name or "permission" in name
                else "AI_PROVIDER_FAILED"
            )
            raise BailianAudioError(error_type, usage) from None
