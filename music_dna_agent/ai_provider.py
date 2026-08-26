"""Provider-neutral, cost-aware access to supported online text models."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import urlparse

ProviderName = Literal["openai", "aliyun_bailian"]
CapabilityTier = Literal["standard", "advanced"]
CostTier = Literal["low", "medium", "high"]
ProviderProtocol = Literal["responses", "chat_completions"]

LOCAL_PROVIDER = "local"
OPENAI_PROVIDER = "openai"
ALIYUN_BAILIAN_PROVIDER = "aliyun_bailian"
FUTURE_PROVIDERS = frozenset({"deepseek", "kimi"})
ALIYUN_BAILIAN_DEFAULT_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"


class AIProviderError(RuntimeError):
    """A provider request or response failed without exposing credentials."""


@dataclass(frozen=True)
class ModelProfile:
    """Stable routing metadata; volatile numeric prices belong in a separate price table."""

    provider: ProviderName
    model: str
    display_name: str
    capability_tier: CapabilityTier
    cost_tier: CostTier
    supports_reasoning: bool
    protocol: ProviderProtocol


MODEL_PROFILES = (
    ModelProfile(
        provider=OPENAI_PROVIDER,
        model="gpt-5.6-luna",
        display_name="OpenAI GPT-5.6 Luna",
        capability_tier="standard",
        cost_tier="low",
        supports_reasoning=True,
        protocol="responses",
    ),
    ModelProfile(
        provider=OPENAI_PROVIDER,
        model="gpt-5.6-terra",
        display_name="OpenAI GPT-5.6 Terra",
        capability_tier="advanced",
        cost_tier="high",
        supports_reasoning=True,
        protocol="responses",
    ),
    ModelProfile(
        provider=ALIYUN_BAILIAN_PROVIDER,
        model="qwen-turbo",
        display_name="Qwen Turbo",
        capability_tier="standard",
        cost_tier="low",
        supports_reasoning=False,
        protocol="chat_completions",
    ),
    ModelProfile(
        provider=ALIYUN_BAILIAN_PROVIDER,
        model="qwen-plus",
        display_name="Qwen Plus",
        capability_tier="advanced",
        cost_tier="medium",
        supports_reasoning=True,
        protocol="chat_completions",
    ),
    ModelProfile(
        provider=ALIYUN_BAILIAN_PROVIDER,
        model="qwen3.7-plus",
        display_name="Qwen3.7 Plus",
        capability_tier="advanced",
        cost_tier="medium",
        supports_reasoning=True,
        protocol="chat_completions",
    ),
)
MODEL_PROFILE_INDEX = {(profile.provider, profile.model): profile for profile in MODEL_PROFILES}
SUPPORTED_PROVIDERS = frozenset(profile.provider for profile in MODEL_PROFILES)


@dataclass(frozen=True)
class AIProviderConfig:
    """Runtime-only provider credentials and model selection."""

    provider: ProviderName
    api_key: str = field(repr=False)
    base_url: str | None
    model: str

    def __post_init__(self) -> None:
        provider = str(self.provider).strip()
        model = str(self.model).strip()
        api_key = self.api_key.strip() if isinstance(self.api_key, str) else ""
        if provider not in SUPPORTED_PROVIDERS:
            raise ValueError("Unsupported AI provider.")
        if not api_key:
            raise ValueError("An API key is required for the selected AI provider.")
        if (provider, model) not in MODEL_PROFILE_INDEX:
            raise ValueError("The selected model is not available for this AI provider.")
        _validate_base_url(provider, self.base_url)
        object.__setattr__(self, "provider", provider)
        object.__setattr__(self, "api_key", api_key)
        object.__setattr__(self, "model", model)

    @property
    def profile(self) -> ModelProfile:
        return MODEL_PROFILE_INDEX[(self.provider, self.model)]


@dataclass(frozen=True)
class AIUsage:
    """Provider-neutral token usage; unknown values remain None."""

    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    provider: ProviderName
    model: str


@dataclass(frozen=True)
class AITextResult:
    """Normalized online text result ready for business-level parsing."""

    text: str
    usage: AIUsage


def list_model_profiles(provider: ProviderName | None = None) -> tuple[ModelProfile, ...]:
    """Return immutable routing metadata without credentials or live pricing."""
    if provider is None:
        return MODEL_PROFILES
    if provider not in SUPPORTED_PROVIDERS:
        raise ValueError("Unsupported AI provider.")
    return tuple(profile for profile in MODEL_PROFILES if profile.provider == provider)


def resolve_bailian_base_url() -> str:
    """Resolve a runtime-only Bailian endpoint without exposing it in the regular UI."""
    return os.environ.get("DASHSCOPE_BASE_URL", ALIYUN_BAILIAN_DEFAULT_BASE_URL).strip()


def _validate_base_url(provider: str, base_url: str | None) -> None:
    if provider == OPENAI_PROVIDER:
        if base_url is not None:
            raise ValueError("OpenAI uses its default API endpoint in this version.")
        return
    if not isinstance(base_url, str) or not base_url.strip():
        raise ValueError("A Bailian base URL is required.")
    parsed = urlparse(base_url.strip())
    hostname = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not (
        hostname == "aliyuncs.com" or hostname.endswith(".aliyuncs.com")
    ):
        raise ValueError("The Bailian base URL must be an official HTTPS aliyuncs.com endpoint.")
    if not parsed.path.rstrip("/").endswith("/compatible-mode/v1"):
        raise ValueError("The Bailian base URL must use the compatible-mode/v1 endpoint.")


def _create_client(config: AIProviderConfig) -> Any:
    """Create the SDK client only for an explicit online request."""
    from openai import OpenAI

    if config.base_url is None:
        return OpenAI(api_key=config.api_key)
    return OpenAI(api_key=config.api_key, base_url=config.base_url)


def _read_value(source: object | None, name: str) -> object | None:
    if source is None:
        return None
    if isinstance(source, dict):
        return source.get(name)
    return getattr(source, name, None)


def _token_value(source: object | None, name: str) -> int | None:
    value = _read_value(source, name)
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _normalize_usage(
    raw_usage: object | None,
    config: AIProviderConfig,
    *,
    input_field: str,
    output_field: str,
) -> AIUsage:
    return AIUsage(
        input_tokens=_token_value(raw_usage, input_field),
        output_tokens=_token_value(raw_usage, output_field),
        total_tokens=_token_value(raw_usage, "total_tokens"),
        provider=config.provider,
        model=config.model,
    )


def _responses_result(client: object, config: AIProviderConfig, prompt: str) -> AITextResult:
    response = client.responses.create(
        model=config.model,
        reasoning={"effort": "medium"},
        input=prompt,
    )
    text = _read_value(response, "output_text")
    usage = _normalize_usage(
        _read_value(response, "usage"),
        config,
        input_field="input_tokens",
        output_field="output_tokens",
    )
    return _validated_result(text, usage)


def _chat_completions_result(
    client: object,
    config: AIProviderConfig,
    prompt: str,
) -> AITextResult:
    response = client.chat.completions.create(
        model=config.model,
        messages=[{"role": "user", "content": prompt}],
    )
    choices = _read_value(response, "choices")
    first_choice = choices[0] if isinstance(choices, (list, tuple)) and choices else None
    message = _read_value(first_choice, "message")
    text = _read_value(message, "content")
    usage = _normalize_usage(
        _read_value(response, "usage"),
        config,
        input_field="prompt_tokens",
        output_field="completion_tokens",
    )
    return _validated_result(text, usage)


def _validated_result(text: object | None, usage: AIUsage) -> AITextResult:
    if not isinstance(text, str) or not text.strip():
        raise AIProviderError("The AI provider returned an empty text response.")
    return AITextResult(text=text.strip(), usage=usage)


def generate_text(
    config: AIProviderConfig,
    prompt: str,
    *,
    client: object | None = None,
) -> AITextResult:
    """Generate text through the configured protocol and normalize token usage."""
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Prompt cannot be empty.")
    try:
        resolved_client = client if client is not None else _create_client(config)
        if config.profile.protocol == "responses":
            return _responses_result(resolved_client, config, prompt.strip())
        return _chat_completions_result(resolved_client, config, prompt.strip())
    except AIProviderError:
        raise
    except Exception:
        raise AIProviderError("The AI provider request failed.") from None
