"""One-job orchestration independent of concrete provider protocols."""

from __future__ import annotations

import time
from pathlib import Path

from cloud_gateway.api_models import LyricGenerationResult
from cloud_gateway.lyric_validation import validate_lyric_versions
from cloud_gateway.prompt_compiler import compile_professional_suno_prompt
from cloud_gateway.providers.base import AudioUnderstandingProvider, TextGenerationProvider
from cloud_gateway.resolver import ResolvedMusicDNA, resolve_music_dna
from cloud_gateway.schemas import AudioProviderInput, DeepAnalysisResult, LyricGenerationInput
from cloud_gateway.storage import GatewayStorage


def compile_suno_prompt(resolved: ResolvedMusicDNA) -> str:
    """Compatibility entry point for existing callers."""
    return compile_professional_suno_prompt(resolved).prompt_en


def chinese_reference(resolved: ResolvedMusicDNA) -> str:
    """Compatibility entry point for existing callers."""
    return compile_professional_suno_prompt(resolved).reference_zh


class AnalysisOrchestrator:
    def __init__(
        self,
        storage: GatewayStorage,
        audio_provider: AudioUnderstandingProvider,
    ) -> None:
        self.storage = storage
        self.audio_provider = audio_provider

    def process(
        self,
        job_id: str,
        installation_id: str,
        provider_input: AudioProviderInput,
    ) -> None:
        started = time.monotonic()
        self.storage.mark_running(
            job_id,
            self.audio_provider.model,
            None,
        )
        try:
            provider_result = self.audio_provider.analyze(provider_input)
            music_dna = provider_result.music_dna
            lyric_dna = provider_result.lyric_dna
            resolved = resolve_music_dna(provider_input.local_estimated_bpm, music_dna)
            professional_prompt = compile_professional_suno_prompt(resolved)
            result = DeepAnalysisResult(
                music_dna=music_dna,
                lyric_dna=lyric_dna,
                resolved_music_dna=resolved,
                suno_prompt=professional_prompt.prompt_en,
                chinese_reference=professional_prompt.reference_zh,
                lyric_versions=[],
                is_fake=music_dna.is_fake,
                usage=provider_result.usage,
            )
            self.storage.record_usage(job_id, provider_result.usage.model_dump_json())
            self.storage.complete(
                job_id,
                result.model_dump_json(),
                int((time.monotonic() - started) * 1000),
            )
        except Exception as error:
            usage = getattr(error, "usage", None)
            if usage is not None:
                self.storage.record_usage(job_id, usage.model_dump_json())
            self.storage.fail(
                job_id,
                getattr(error, "error_type", "PROVIDER_FAILED"),
                int((time.monotonic() - started) * 1000),
            )
        finally:
            if provider_input.file_path:
                Path(provider_input.file_path).unlink(missing_ok=True)


class LyricGenerationOrchestrator:
    def __init__(
        self,
        storage: GatewayStorage,
        text_provider: TextGenerationProvider,
    ) -> None:
        self.storage = storage
        self.text_provider = text_provider

    def process(
        self,
        generation_id: str,
        analysis_result: DeepAnalysisResult,
        *,
        reference_lyrics: str,
        theme: str,
        language: str,
    ) -> None:
        self.storage.mark_lyric_generation_running(generation_id)
        provider_usage = None
        try:
            resolved = analysis_result.resolved_music_dna
            if resolved is None:
                resolved = resolve_music_dna(None, analysis_result.music_dna)
            target_structure = analysis_result.lyric_dna.structure or [
                section.section_type for section in analysis_result.music_dna.sections
            ]
            if not target_structure:
                target_structure = ["Verse", "Chorus"]
            generation_input = LyricGenerationInput(
                music_dna=analysis_result.music_dna,
                resolved_music_dna=resolved,
                lyric_dna=analysis_result.lyric_dna,
                professional_prompt=analysis_result.suno_prompt,
                target_structure=target_structure,
                reference_lyrics=reference_lyrics,
                theme=theme,
                language=language,
            )
            provider_result = self.text_provider.generate_lyrics(generation_input)
            provider_usage = provider_result.usage
            issues = validate_lyric_versions(
                provider_result.lyrics,
                target_structure=target_structure,
                reference_lyrics=reference_lyrics,
            )
            result = LyricGenerationResult(
                lyrics=provider_result.lyrics,
                validation_issues=issues,
            )
            if any(issue.severity == "error" for issue in issues):
                self.storage.fail_lyric_generation(
                    generation_id,
                    "LYRIC_VALIDATION_FAILED",
                    result_json=result.model_dump_json(),
                    usage_json=provider_usage.model_dump_json(),
                )
                return
            self.storage.complete_lyric_generation(
                generation_id,
                result.model_dump_json(),
                provider_usage.model_dump_json(),
            )
        except Exception as error:
            usage = getattr(error, "usage", None) or provider_usage
            self.storage.fail_lyric_generation(
                generation_id,
                getattr(error, "error_type", "TEXT_PROVIDER_FAILED"),
                usage_json=usage.model_dump_json() if usage is not None else None,
            )
