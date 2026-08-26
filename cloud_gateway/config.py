"""Centralized gateway configuration."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class GatewayConfig:
    database_path: Path
    invite_code: str
    free_daily_analysis_limit: int = 15
    # Keep raw audio below the provider's 10 MB Base64-string ceiling after encoding.
    max_audio_size_bytes: int = 7_500_000
    max_audio_duration_seconds: int = 3 * 60 * 60
    temporary_file_ttl_seconds: int = 60 * 60
    analysis_result_retention_days: int = 90
    invite_required: bool = True
    audio_provider: str = "fake"
    text_provider: str = "fake"
    text_model: str = "qwen3.7-plus"
    server_timezone: str = "Asia/Shanghai"
    pipeline_version: str = "fake-v1"
    bailian_api_key: str = field(default="", repr=False)
    bailian_base_url: str = ""
    audio_model: str = "fake-audio-v1"
    temporary_audio_directory: Optional[Path] = None

    def timezone(self) -> ZoneInfo:
        return ZoneInfo(self.server_timezone)
