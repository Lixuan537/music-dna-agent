"""FastAPI entrypoint for the Phase 1 fake vertical slice."""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException

from cloud_gateway.api_models import (
    AnalysisJob,
    CreateJobRequest,
    CreateLyricGenerationRequest,
    GatewayCapabilities,
    LyricGeneration,
    QuotaResponse,
    RegistrationRequest,
    RegistrationResponse,
)
from cloud_gateway.config import GatewayConfig
from cloud_gateway.orchestrator import AnalysisOrchestrator, LyricGenerationOrchestrator
from cloud_gateway.providers import (
    DEFAULT_BAILIAN_TEXT_MODEL,
    BailianAudioConfig,
    BailianAudioUnderstandingProvider,
    BailianTextConfig,
    BailianTextGenerationProvider,
    FakeAudioUnderstandingProvider,
    FakeTextGenerationProvider,
)
from cloud_gateway.schemas import AudioProviderInput
from cloud_gateway.storage import GatewayStorage, GatewayStorageError
from cloud_gateway.temporary_audio import ALLOWED_AUDIO_TYPES, TemporaryAudioStore


def create_app(
    config: GatewayConfig | None = None, *, audio_provider=None, text_provider=None
) -> FastAPI:
    default_data_root = Path(
        os.environ.get(
            "MUSIC_DNA_AGENT_DATA_DIR",
            Path.home() / "Library" / "Application Support" / "MusicDNAgent",
        )
    )
    active = config or GatewayConfig(
        database_path=Path(
            os.environ.get("MUSIC_DNA_GATEWAY_DB", default_data_root / "gateway.sqlite3")
        ),
        invite_code=os.environ.get("MUSIC_DNA_GATEWAY_INVITE", ""),
        audio_provider=os.environ.get("AUDIO_PROVIDER", "fake"),
        audio_model=os.environ.get("AUDIO_MODEL", "qwen3.5-omni-plus"),
        text_provider=os.environ.get("TEXT_PROVIDER", "none"),
        text_model=os.environ.get("TEXT_MODEL", DEFAULT_BAILIAN_TEXT_MODEL),
        bailian_api_key=os.environ.get("BAILIAN_API_KEY", ""),
        bailian_base_url=os.environ.get("BAILIAN_BASE_URL", ""),
        pipeline_version="real-audio-v1",
    )
    storage = GatewayStorage(active)
    if audio_provider is not None:
        audio = audio_provider
    elif active.audio_provider == "bailian":
        audio = BailianAudioUnderstandingProvider(
            BailianAudioConfig(
                api_key=active.bailian_api_key,
                base_url=active.bailian_base_url,
                model=active.audio_model,
            )
        )
    else:
        audio = FakeAudioUnderstandingProvider()
    text = text_provider
    if text is None:
        if active.text_provider == "fake":
            text = FakeTextGenerationProvider()
        elif active.text_provider == "bailian":
            text = BailianTextGenerationProvider(
                BailianTextConfig(
                    api_key=active.bailian_api_key,
                    base_url=active.bailian_base_url,
                    model=active.text_model,
                )
            )
    temporary_audio = TemporaryAudioStore(active)
    temporary_audio.cleanup_stale()
    orchestrator = AnalysisOrchestrator(storage, audio)
    lyric_orchestrator = LyricGenerationOrchestrator(storage, text) if text else None
    app = FastAPI(title="Music DNA Cloud Gateway", version="1")
    app.state.storage = storage
    app.state.orchestrator = orchestrator
    app.state.audio_provider = audio
    app.state.text_provider = text
    app.state.lyric_orchestrator = lyric_orchestrator
    app.state.temporary_audio = temporary_audio
    app.state.config = active

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    def installation_id(authorization: str = Header(default="")) -> str:
        if not authorization.startswith("Bearer "):
            raise HTTPException(
                401,
                detail={
                    "code": "UNAUTHORIZED_INSTALLATION",
                    "message": "Installation token is required.",
                },
            )
        try:
            return storage.authenticate(authorization[7:])
        except GatewayStorageError as error:
            raise HTTPException(401, detail={"code": error.code, "message": str(error)}) from None

    @app.post("/v1/installations/register", response_model=RegistrationResponse)
    def register(request: RegistrationRequest) -> RegistrationResponse:
        try:
            install_id, token = storage.register(request.installation_uuid, request.invite_code)
            return RegistrationResponse(installation_id=install_id, token=token)
        except GatewayStorageError as error:
            raise HTTPException(403, detail={"code": error.code, "message": str(error)}) from None

    @app.get("/v1/quota", response_model=QuotaResponse)
    def quota(install_id: str = Depends(installation_id)) -> QuotaResponse:
        return storage.quota(install_id)

    @app.get("/v1/capabilities", response_model=GatewayCapabilities)
    def capabilities(install_id: str = Depends(installation_id)) -> GatewayCapabilities:
        return GatewayCapabilities(
            audio_provider=active.audio_provider,
            audio_model=audio.model,
            is_fake=active.audio_provider == "fake",
            max_audio_size_bytes=active.max_audio_size_bytes,
            max_audio_duration_seconds=active.max_audio_duration_seconds,
            supported_audio_formats=sorted(
                suffix.removeprefix(".") for suffix in ALLOWED_AUDIO_TYPES
            ),
            audio_preprocessing_supported=True,
            lyrics_generation_supported=text is not None,
            text_provider=text.name if text else None,
            text_model=text.model if text else None,
        )

    @app.post("/v1/analysis-jobs", response_model=AnalysisJob)
    def create_job(
        request: CreateJobRequest,
        background_tasks: BackgroundTasks,
        install_id: str = Depends(installation_id),
    ) -> AnalysisJob:
        try:
            prepared_audio_hash = request.prepared_audio_hash or request.audio_hash
            if request.prepared_audio_hash and request.prepared_audio_hash != request.audio_hash:
                raise GatewayStorageError(
                    "INVALID_REQUEST", "Prepared audio hash fields do not match."
                )
            job, created = storage.create_reserved_job(
                install_id,
                request_id=request.request_id,
                audio_hash=prepared_audio_hash,
                source_audio_hash=request.source_audio_hash,
                file_size_bytes=request.file_size_bytes,
                audio_duration_seconds=request.audio_duration_seconds,
            )
            if created:
                try:
                    if request.audio_base64 and active.audio_provider == "bailian":
                        provider_input = temporary_audio.create(
                            audio_base64=request.audio_base64,
                            file_name=request.file_name,
                            mime_type=request.mime_type,
                            expected_hash=prepared_audio_hash,
                            reference_lyrics=request.reference_lyrics,
                        )
                        storage.update_audio_metadata(
                            job.id,
                            provider_input.file_path.stat().st_size,
                            provider_input.duration_seconds,
                        )
                    elif active.audio_provider == "bailian":
                        raise GatewayStorageError(
                            "MISSING_AUDIO", "A validated audio upload is required."
                        )
                    else:
                        provider_input = AudioProviderInput(
                            audio_hash=prepared_audio_hash,
                            duration_seconds=request.audio_duration_seconds,
                            file_name=request.file_name,
                            mime_type=request.mime_type,
                            reference_lyrics=request.reference_lyrics,
                        )
                except GatewayStorageError as error:
                    storage.fail(job.id, error.code, 0)
                    raise
                background_tasks.add_task(orchestrator.process, job.id, install_id, provider_input)
            return job
        except GatewayStorageError as error:
            status = 429 if error.code == "DAILY_QUOTA_EXCEEDED" else 400
            raise HTTPException(
                status, detail={"code": error.code, "message": str(error)}
            ) from None

    @app.get("/v1/analysis-jobs/by-source", response_model=AnalysisJob)
    def find_job_by_source(
        source_audio_hash: str = Header(alias="X-Music-DNA-Source-Hash"),
        install_id: str = Depends(installation_id),
    ) -> AnalysisJob:
        if not re.fullmatch(r"[a-f0-9]{64}", source_audio_hash):
            raise HTTPException(
                400,
                detail={"code": "INVALID_AUDIO_HASH", "message": "Audio hash is invalid."},
            )
        try:
            return storage.find_job_by_source_hash(install_id, source_audio_hash)
        except GatewayStorageError as error:
            raise HTTPException(404, detail={"code": error.code, "message": str(error)}) from None

    @app.get("/v1/analysis-jobs/{job_id}", response_model=AnalysisJob)
    def get_job(job_id: str, install_id: str = Depends(installation_id)) -> AnalysisJob:
        try:
            return storage.get_job(install_id, job_id)
        except GatewayStorageError as error:
            raise HTTPException(404, detail={"code": error.code, "message": str(error)}) from None

    @app.post(
        "/v1/analysis-jobs/{job_id}/lyrics",
        response_model=LyricGeneration,
    )
    def create_lyrics(
        job_id: str,
        request: CreateLyricGenerationRequest,
        background_tasks: BackgroundTasks,
        install_id: str = Depends(installation_id),
    ) -> LyricGeneration:
        if text is None or lyric_orchestrator is None:
            raise HTTPException(
                400,
                detail={
                    "code": "CAPABILITY_MISMATCH",
                    "message": "Lyrics generation is not enabled on this Gateway.",
                },
            )
        try:
            analysis_job = storage.get_job(install_id, job_id)
            if analysis_job.status != "completed" or analysis_job.result is None:
                raise GatewayStorageError(
                    "ANALYSIS_NOT_COMPLETED",
                    "Lyrics can only be generated from a completed analysis job.",
                )
            fingerprint_payload = {
                "analysis_job_id": job_id,
                "reference_lyrics_hash": hashlib.sha256(
                    request.reference_lyrics.encode("utf-8")
                ).hexdigest(),
                "theme": request.theme.strip(),
                "language": request.language,
                "provider": text.name,
                "model": text.model,
            }
            fingerprint = hashlib.sha256(
                json.dumps(fingerprint_payload, sort_keys=True).encode("utf-8")
            ).hexdigest()
            generation, created = storage.create_lyric_generation(
                install_id,
                analysis_job_id=job_id,
                request_id=request.request_id,
                provider=text.name,
                model=text.model,
                input_fingerprint=fingerprint,
            )
            if created:
                background_tasks.add_task(
                    lyric_orchestrator.process,
                    generation.id,
                    analysis_job.result,
                    reference_lyrics=request.reference_lyrics,
                    theme=request.theme.strip(),
                    language=request.language,
                )
            return generation
        except GatewayStorageError as error:
            status = 404 if error.code == "JOB_NOT_FOUND" else 400
            raise HTTPException(
                status, detail={"code": error.code, "message": str(error)}
            ) from None

    @app.get(
        "/v1/lyric-generations/{generation_id}",
        response_model=LyricGeneration,
    )
    def get_lyrics(
        generation_id: str,
        install_id: str = Depends(installation_id),
    ) -> LyricGeneration:
        try:
            return storage.get_lyric_generation(install_id, generation_id)
        except GatewayStorageError as error:
            raise HTTPException(404, detail={"code": error.code, "message": str(error)}) from None

    @app.get(
        "/v1/analysis-jobs/{job_id}/lyrics/latest",
        response_model=LyricGeneration,
    )
    def latest_lyrics(
        job_id: str,
        install_id: str = Depends(installation_id),
    ) -> LyricGeneration:
        try:
            storage.get_job(install_id, job_id)
            return storage.find_latest_lyric_generation(install_id, job_id)
        except GatewayStorageError as error:
            raise HTTPException(404, detail={"code": error.code, "message": str(error)}) from None

    return app
