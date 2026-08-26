"""Desktop-facing aliases for the versioned Gateway contract."""

from cloud_gateway.api_models import (
    AnalysisJob,
    GatewayCapabilities,
    LyricGeneration,
    QuotaResponse,
    RegistrationResponse,
)
from cloud_gateway.schemas import DeepAnalysisResult

__all__ = [
    "AnalysisJob",
    "DeepAnalysisResult",
    "GatewayCapabilities",
    "LyricGeneration",
    "QuotaResponse",
    "RegistrationResponse",
]
