"""Tests for provider-neutral, cost-aware AI text access."""

from types import SimpleNamespace

import pytest

from music_dna_agent.ai_provider import (
    ALIYUN_BAILIAN_DEFAULT_BASE_URL,
    FUTURE_PROVIDERS,
    AIProviderConfig,
    AIProviderError,
    AITextResult,
    generate_text,
    list_model_profiles,
    resolve_bailian_base_url,
)

SECRET = "unit-test-secret-value"


def openai_config(**overrides: object) -> AIProviderConfig:
    values: dict[str, object] = {
        "provider": "openai",
        "api_key": SECRET,
        "base_url": None,
        "model": "gpt-5.6-terra",
    }
    values.update(overrides)
    return AIProviderConfig(**values)  # type: ignore[arg-type]


def bailian_config(**overrides: object) -> AIProviderConfig:
    values: dict[str, object] = {
        "provider": "aliyun_bailian",
        "api_key": SECRET,
        "base_url": ALIYUN_BAILIAN_DEFAULT_BASE_URL,
        "model": "qwen3.7-plus",
    }
    values.update(overrides)
    return AIProviderConfig(**values)  # type: ignore[arg-type]


def test_model_profiles_include_capability_cost_and_protocol_metadata() -> None:
    openai_profiles = list_model_profiles("openai")
    bailian_profiles = list_model_profiles("aliyun_bailian")

    assert {profile.protocol for profile in openai_profiles} == {"responses"}
    assert {profile.protocol for profile in bailian_profiles} == {"chat_completions"}
    assert {profile.cost_tier for profile in openai_profiles + bailian_profiles} <= {
        "low",
        "medium",
        "high",
    }
    assert all(
        profile.display_name and profile.capability_tier for profile in list_model_profiles()
    )
    assert FUTURE_PROVIDERS == {"deepseek", "kimi"}
    qwen37 = next(profile for profile in bailian_profiles if profile.model == "qwen3.7-plus")
    assert qwen37.display_name == "Qwen3.7 Plus"
    assert qwen37.capability_tier == "advanced"
    assert qwen37.cost_tier == "medium"
    assert qwen37.supports_reasoning is True
    assert qwen37.protocol == "chat_completions"


@pytest.mark.parametrize("config_factory", [openai_config, bailian_config])
def test_supported_provider_configuration_hides_api_key(config_factory) -> None:
    config = config_factory()

    assert SECRET not in repr(config)
    assert config.profile.provider == config.provider
    assert config.profile.model == config.model


@pytest.mark.parametrize("provider", ["unknown", "deepseek", "kimi"])
def test_unknown_or_future_provider_is_rejected_without_secret(provider: str) -> None:
    with pytest.raises(ValueError) as captured:
        AIProviderConfig(
            provider=provider,  # type: ignore[arg-type]
            api_key=SECRET,
            base_url=None,
            model="some-model",
        )
    assert SECRET not in str(captured.value)


@pytest.mark.parametrize(
    ("config_factory", "wrong_model"),
    [(openai_config, "qwen3.7-plus"), (bailian_config, "gpt-5.6-terra")],
)
def test_provider_and_model_mismatch_is_rejected(config_factory, wrong_model: str) -> None:
    with pytest.raises(ValueError, match="not available") as captured:
        config_factory(model=wrong_model)
    assert SECRET not in str(captured.value)


def test_bailian_requires_official_compatible_https_endpoint() -> None:
    for base_url in (
        None,
        "http://dashscope.aliyuncs.com/compatible-mode/v1",
        "https://evil.test/v1",
        "https://example.cn-beijing.maas.aliyuncs.com/v1",
    ):
        with pytest.raises(ValueError):
            bailian_config(base_url=base_url)


@pytest.mark.parametrize(
    "base_url",
    [
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "https://workspace-id.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
    ],
)
def test_bailian_accepts_beijing_compatible_endpoints(base_url: str) -> None:
    assert bailian_config(base_url=base_url).base_url == base_url


def test_bailian_base_url_can_be_overridden_at_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    workspace_url = (
        "https://workspace-id.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
    )
    monkeypatch.setenv("DASHSCOPE_BASE_URL", workspace_url)
    assert resolve_bailian_base_url() == workspace_url


@pytest.mark.parametrize("config_factory", [openai_config, bailian_config])
def test_online_provider_requires_api_key_without_leaking_value(config_factory) -> None:
    with pytest.raises(ValueError, match="API key is required") as captured:
        config_factory(api_key=" ")
    assert SECRET not in str(captured.value)


def test_openai_fake_responses_returns_normalized_text_and_usage() -> None:
    captured: dict[str, object] = {}

    class FakeResponses:
        def create(self, **kwargs: object) -> SimpleNamespace:
            captured.update(kwargs)
            return SimpleNamespace(
                output_text="  generated package  ",
                usage=SimpleNamespace(input_tokens=120, output_tokens=80, total_tokens=200),
            )

    result = generate_text(
        openai_config(),
        "create music",
        client=SimpleNamespace(responses=FakeResponses()),
    )

    assert isinstance(result, AITextResult)
    assert result.text == "generated package"
    assert result.usage.input_tokens == 120
    assert result.usage.output_tokens == 80
    assert result.usage.total_tokens == 200
    assert result.usage.provider == "openai"
    assert result.usage.model == "gpt-5.6-terra"
    assert captured == {
        "model": "gpt-5.6-terra",
        "reasoning": {"effort": "medium"},
        "input": "create music",
    }


def test_bailian_fake_chat_completions_returns_normalized_text_and_usage() -> None:
    captured: dict[str, object] = {}

    class FakeCompletions:
        def create(self, **kwargs: object) -> SimpleNamespace:
            captured.update(kwargs)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="Qwen package"))],
                usage={"prompt_tokens": 90, "completion_tokens": 60, "total_tokens": 150},
            )

    client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
    result = generate_text(bailian_config(), "create music", client=client)

    assert isinstance(result, AITextResult)
    assert result.text == "Qwen package"
    assert result.usage.input_tokens == 90
    assert result.usage.output_tokens == 60
    assert result.usage.total_tokens == 150
    assert result.usage.provider == "aliyun_bailian"
    assert result.usage.model == "qwen3.7-plus"
    assert captured == {
        "model": "qwen3.7-plus",
        "messages": [{"role": "user", "content": "create music"}],
    }


@pytest.mark.parametrize("config_factory", [openai_config, bailian_config])
def test_missing_usage_remains_unknown(config_factory) -> None:
    config = config_factory()
    if config.provider == "openai":
        client = SimpleNamespace(
            responses=SimpleNamespace(
                create=lambda **_kwargs: SimpleNamespace(output_text="text", usage=None)
            )
        )
    else:
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **_kwargs: SimpleNamespace(
                        choices=[SimpleNamespace(message=SimpleNamespace(content="text"))]
                    )
                )
            )
        )

    usage = generate_text(config, "prompt", client=client).usage
    assert usage.input_tokens is None
    assert usage.output_tokens is None
    assert usage.total_tokens is None


@pytest.mark.parametrize("config_factory", [openai_config, bailian_config])
def test_empty_provider_text_fails_safely(config_factory) -> None:
    config = config_factory()
    if config.provider == "openai":
        client = SimpleNamespace(
            responses=SimpleNamespace(
                create=lambda **_kwargs: SimpleNamespace(output_text=" ", usage=None)
            )
        )
    else:
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **_kwargs: SimpleNamespace(
                        choices=[SimpleNamespace(message=SimpleNamespace(content=""))]
                    )
                )
            )
        )

    with pytest.raises(AIProviderError, match="empty text") as captured:
        generate_text(config, "prompt", client=client)
    assert SECRET not in str(captured.value)


def test_fake_client_failure_does_not_leak_key_or_attempt_network() -> None:
    class FailingResponses:
        def create(self, **_kwargs: object) -> None:
            raise RuntimeError(f"request failed with {SECRET}")

    with pytest.raises(AIProviderError, match="provider request failed") as captured:
        generate_text(
            openai_config(),
            "prompt",
            client=SimpleNamespace(responses=FailingResponses()),
        )
    assert SECRET not in str(captured.value)


def test_business_call_signature_is_provider_neutral() -> None:
    class FakeResponses:
        def create(self, **_kwargs: object) -> SimpleNamespace:
            return SimpleNamespace(output_text="OpenAI", usage=None)

    class FakeCompletions:
        def create(self, **_kwargs: object) -> SimpleNamespace:
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="Qwen"))],
                usage=None,
            )

    openai_result = generate_text(
        openai_config(),
        "same prompt",
        client=SimpleNamespace(responses=FakeResponses()),
    )
    qwen_result = generate_text(
        bailian_config(),
        "same prompt",
        client=SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions())),
    )
    assert (openai_result.text, qwen_result.text) == ("OpenAI", "Qwen")
