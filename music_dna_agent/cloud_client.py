"""Small desktop client for the versioned Music DNA Gateway API."""

from __future__ import annotations

import base64
import time
from collections.abc import Callable
from typing import Any, Protocol

import httpx

from music_dna_agent.audio_preparation import PreparedAudio
from music_dna_agent.cloud_models import (
    AnalysisJob,
    GatewayCapabilities,
    LyricGeneration,
    QuotaResponse,
    RegistrationResponse,
)
from music_dna_agent.installation_identity import (
    InstallationIdentity,
    InstallationIdentityStore,
    normalize_gateway_url,
)


class CloudGatewayError(Exception):
    def __init__(self, code: str, message: str, http_status: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.http_status = http_status


CANONICAL_AUDIO_MIME_TYPES = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".aac": "audio/aac",
    ".m4a": "audio/mp4",
    ".amr": "audio/amr",
    ".3gp": "audio/3gpp",
    ".3gpp": "audio/3gpp",
}

CLOUD_HTTP_TIMEOUT_SECONDS = 10.0
CLOUD_AUDIO_UPLOAD_TIMEOUT_SECONDS = 120.0
CLOUD_JOB_POLL_INTERVAL_SECONDS = 2.0
CLOUD_JOB_FOREGROUND_WAIT_SECONDS = 180.0


def canonical_audio_mime_type(file_name: str) -> str | None:
    suffix = "." + file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    return CANONICAL_AUDIO_MIME_TYPES.get(suffix)


class HTTPTransport(Protocol):
    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response: ...


class CloudClient:
    def __init__(
        self,
        base_url: str,
        identity_store: InstallationIdentityStore,
        *,
        transport: HTTPTransport | None = None,
        timeout_seconds: float = CLOUD_HTTP_TIMEOUT_SECONDS,
        foreground_wait_seconds: float = CLOUD_JOB_FOREGROUND_WAIT_SECONDS,
    ) -> None:
        self.base_url = normalize_gateway_url(base_url)
        self.identity_store = identity_store
        self.transport = transport or httpx.Client(timeout=timeout_seconds)
        self.timeout_seconds = timeout_seconds
        self.foreground_wait_seconds = foreground_wait_seconds

    def register(self, invite_code: str) -> InstallationIdentity:
        identity = self.identity()
        data = self._request(
            "POST",
            "/v1/installations/register",
            json={"installation_uuid": identity.installation_uuid, "invite_code": invite_code},
            authenticated=False,
        )
        response = RegistrationResponse.model_validate(data)
        registered = InstallationIdentity(
            identity.installation_uuid,
            response.installation_id,
            response.token,
            self.base_url,
        )
        self.identity_store.save(registered)
        return registered

    def identity(self) -> InstallationIdentity:
        return self.identity_store.load_for_gateway(self.base_url)

    def invalidate_registration(self) -> InstallationIdentity:
        return self.identity_store.clear_registration(self.base_url)

    def get_quota(self) -> QuotaResponse:
        return QuotaResponse.model_validate(self._request("GET", "/v1/quota"))

    def get_capabilities(self) -> GatewayCapabilities:
        return GatewayCapabilities.model_validate(self._request("GET", "/v1/capabilities"))

    def create_analysis_job(
        self,
        *,
        prepared_audio: PreparedAudio,
        request_id: str,
        source_audio_hash: str | None = None,
        reference_lyrics: str = "",
    ) -> AnalysisJob:
        mime_type = (
            canonical_audio_mime_type(prepared_audio.prepared_name) or "application/octet-stream"
        )
        payload = {
            "request_id": request_id,
            "source_audio_hash": source_audio_hash,
            "prepared_audio_hash": prepared_audio.sha256,
            "audio_hash": prepared_audio.sha256,
            "file_size_bytes": prepared_audio.prepared_size_bytes,
            "audio_duration_seconds": prepared_audio.duration_seconds,
            "file_name": prepared_audio.prepared_name,
            "mime_type": mime_type,
            "audio_base64": base64.b64encode(prepared_audio.audio_bytes).decode("ascii"),
            "reference_lyrics": reference_lyrics,
        }
        return AnalysisJob.model_validate(
            self._request(
                "POST",
                "/v1/analysis-jobs",
                json=payload,
                timeout=CLOUD_AUDIO_UPLOAD_TIMEOUT_SECONDS,
            )
        )

    def get_job(self, job_id: str) -> AnalysisJob:
        return AnalysisJob.model_validate(self._request("GET", f"/v1/analysis-jobs/{job_id}"))

    def find_job_by_source_hash(self, source_audio_hash: str) -> AnalysisJob:
        return AnalysisJob.model_validate(
            self._request(
                "GET",
                "/v1/analysis-jobs/by-source",
                extra_headers={"X-Music-DNA-Source-Hash": source_audio_hash},
            )
        )

    def poll_job(
        self,
        job_id: str,
        *,
        poll_interval: float = CLOUD_JOB_POLL_INTERVAL_SECONDS,
        foreground_wait_seconds: float | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> AnalysisJob:
        wait_seconds = (
            self.foreground_wait_seconds
            if foreground_wait_seconds is None
            else foreground_wait_seconds
        )
        deadline = monotonic() + wait_seconds
        while True:
            job = self.get_job(job_id)
            if job.status in {"completed", "failed"}:
                return job
            if monotonic() >= deadline:
                return job
            sleep(min(poll_interval, max(0.0, deadline - monotonic())))

    def create_lyric_generation(
        self,
        analysis_job_id: str,
        *,
        request_id: str,
        reference_lyrics: str = "",
        theme: str = "",
        language: str = "zh",
    ) -> LyricGeneration:
        return LyricGeneration.model_validate(
            self._request(
                "POST",
                f"/v1/analysis-jobs/{analysis_job_id}/lyrics",
                json={
                    "request_id": request_id,
                    "reference_lyrics": reference_lyrics,
                    "theme": theme,
                    "language": language,
                },
            )
        )

    def get_lyric_generation(self, generation_id: str) -> LyricGeneration:
        return LyricGeneration.model_validate(
            self._request("GET", f"/v1/lyric-generations/{generation_id}")
        )

    def get_latest_lyric_generation(self, analysis_job_id: str) -> LyricGeneration:
        return LyricGeneration.model_validate(
            self._request("GET", f"/v1/analysis-jobs/{analysis_job_id}/lyrics/latest")
        )

    def poll_lyric_generation(
        self,
        generation_id: str,
        *,
        poll_interval: float = CLOUD_JOB_POLL_INTERVAL_SECONDS,
        foreground_wait_seconds: float | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> LyricGeneration:
        wait_seconds = (
            self.foreground_wait_seconds
            if foreground_wait_seconds is None
            else foreground_wait_seconds
        )
        deadline = monotonic() + wait_seconds
        while True:
            generation = self.get_lyric_generation(generation_id)
            if generation.status in {"completed", "failed"}:
                return generation
            if monotonic() >= deadline:
                return generation
            sleep(min(poll_interval, max(0.0, deadline - monotonic())))

    def _request(
        self,
        method: str,
        path: str,
        *,
        authenticated: bool = True,
        extra_headers: dict[str, str] | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        headers = dict(extra_headers or {})
        if authenticated:
            identity = self.identity()
            if not identity.token:
                raise CloudGatewayError(
                    "UNAUTHORIZED_INSTALLATION", "Connect this installation first."
                )
            headers["Authorization"] = f"Bearer {identity.token}"
        try:
            response = self.transport.request(
                method, self.base_url + path, headers=headers, **kwargs
            )
        except (httpx.TimeoutException, httpx.NetworkError) as error:
            code = (
                "GATEWAY_TIMEOUT"
                if isinstance(error, httpx.TimeoutException)
                else "GATEWAY_UNAVAILABLE"
            )
            raise CloudGatewayError(code, "The cloud gateway is currently unavailable.") from None
        if response.is_error:
            try:
                detail = response.json().get("detail", {})
                code = str(detail.get("code", "GATEWAY_ERROR"))
                message = str(detail.get("message", "The cloud request failed."))
            except (ValueError, AttributeError):
                code, message = "GATEWAY_ERROR", "The cloud request failed."
            raise CloudGatewayError(code, message, response.status_code)
        try:
            return dict(response.json())
        except (ValueError, TypeError):
            raise CloudGatewayError(
                "INVALID_RESPONSE", "The cloud gateway returned invalid data."
            ) from None
