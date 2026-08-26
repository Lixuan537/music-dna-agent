"""HTTP request and response models for Gateway v1."""

from __future__ import annotations

# Pydantic evaluates annotations on Python 3.9, where ``X | None`` is unsupported.
# ruff: noqa: UP045
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from cloud_gateway.lyric_validation import LyricValidationIssue
from cloud_gateway.schemas import DeepAnalysisResult, FullLyricVersion
from cloud_gateway.schemas.provider_result import ProviderUsage


class RegistrationRequest(BaseModel):
    installation_uuid: str
    invite_code: str


class RegistrationResponse(BaseModel):
    installation_id: str
    token: str


class QuotaResponse(BaseModel):
    limit: int
    used: int
    reserved: int
    remaining: int
    reset_at: datetime


class GatewayCapabilities(BaseModel):
    audio_provider: str
    audio_model: str
    is_fake: bool
    max_audio_size_bytes: int
    max_audio_duration_seconds: int
    supported_audio_formats: list[str] = Field(default_factory=list)
    audio_preprocessing_supported: bool = False
    lyrics_generation_supported: bool = False
    text_provider: Optional[str] = None
    text_model: Optional[str] = None


class CreateJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=8, max_length=128)
    source_audio_hash: Optional[str] = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    prepared_audio_hash: Optional[str] = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    # Legacy name retained for older Desktop clients and existing Gateway rows.
    audio_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    file_size_bytes: int = Field(ge=1)
    audio_duration_seconds: Optional[float] = Field(default=None, gt=0)
    file_name: str = ""
    mime_type: str = "application/octet-stream"
    audio_base64: Optional[str] = None
    reference_lyrics: str = Field(default="", max_length=50_000)


class AnalysisJob(BaseModel):
    id: str
    installation_id: str = Field(default="", exclude=True)
    request_id: str
    source_audio_hash: Optional[str] = None
    prepared_audio_hash: Optional[str] = None
    # Legacy prepared-audio hash retained for backward compatibility.
    audio_hash: str
    status: Literal["pending", "running", "completed", "failed"]
    current_step: str
    audio_duration_seconds: Optional[float] = None
    file_size_bytes: int
    cache_hit: bool = False
    provider: str
    audio_model: Optional[str] = None
    text_model: Optional[str] = None
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    latency_ms: Optional[int] = None
    error_type: Optional[str] = None
    pipeline_version: str
    result: Optional[DeepAnalysisResult] = None
    usage: Optional[ProviderUsage] = None


class CreateLyricGenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=8, max_length=128)
    reference_lyrics: str = Field(default="", max_length=50_000)
    theme: str = Field(default="", max_length=500)
    language: str = Field(default="zh", min_length=2, max_length=16)


class LyricGenerationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lyrics: list[FullLyricVersion]
    validation_issues: list[LyricValidationIssue] = Field(default_factory=list)


class LyricGeneration(BaseModel):
    id: str
    analysis_job_id: str
    installation_id: str = Field(default="", exclude=True)
    request_id: str
    status: Literal["pending", "running", "completed", "failed"]
    provider: str
    model: str
    input_fingerprint: str = Field(default="", exclude=True)
    created_at: datetime
    completed_at: Optional[datetime] = None
    error_type: Optional[str] = None
    result: Optional[LyricGenerationResult] = None
    usage: Optional[ProviderUsage] = None


class ErrorResponse(BaseModel):
    code: str
    message: str
