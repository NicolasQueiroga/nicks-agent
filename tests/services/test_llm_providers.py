"""Tests for LLM providers."""

import pytest


@pytest.mark.asyncio
async def test_stub_provider_streams_response():
    """Test that stub provider streams tokens."""
    from app.services.llm.providers import StubProvider

    provider = StubProvider(delay_per_token=0.001)  # Fast for testing

    messages = [{"role": "user", "content": "Hello!"}]

    tokens = []
    async for token in provider.stream_chat(messages):
        tokens.append(token)

    # Should have streamed multiple tokens
    assert len(tokens) > 0

    # Reconstruct the response
    full_response = "".join(tokens)
    assert "Hello!" in full_response  # Should echo the user message
    assert "stub mode" in full_response.lower()


@pytest.mark.asyncio
async def test_stub_provider_properties():
    """Test stub provider name and model properties."""
    from app.services.llm.providers import StubProvider

    provider = StubProvider()

    assert provider.name == "stub"
    assert provider.model == "stub-v1"


@pytest.mark.asyncio
async def test_local_provider_unavailable_raises():
    """Test that local provider raises when endpoint is unavailable."""
    from app.services.llm.base import LocalModelUnavailable
    from app.services.llm.providers import LocalOpenAICompatibleProvider

    provider = LocalOpenAICompatibleProvider(
        base_url="http://localhost:19999/v1",  # Non-existent endpoint
        model="test-model",
        timeout=1,
    )

    messages = [{"role": "user", "content": "Hello"}]

    with pytest.raises((LocalModelUnavailable, ExceptionGroup)):
        async for _ in provider.stream_chat(messages):
            pass


def test_provider_initialization_with_local_llm(monkeypatch):
    """Test provider selection when local LLM is configured."""
    monkeypatch.setenv("LOCAL_LLM_BASE_URL", "http://localhost:11434/v1")
    monkeypatch.setenv("LOCAL_LLM_MODEL", "llama3")

    # Clear cached settings
    from app.core import config

    config.get_settings.cache_clear()
    config.settings = config.get_settings()

    import app.services.llm.selector as selector
    from app.services.llm.providers import LocalOpenAICompatibleProvider
    from app.services.llm.selector import initialize_provider

    selector._primary_provider = None
    selector._fallback_provider = None

    provider = initialize_provider()

    assert isinstance(provider, LocalOpenAICompatibleProvider)
    assert provider.name == "local"


def test_provider_initialization_with_openai_only(monkeypatch):
    """Test provider selection when only OpenAI is configured."""
    # Force no local LLM, only OpenAI
    monkeypatch.setenv("LOCAL_LLM_BASE_URL", "")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4o-mini")

    # Clear cached settings and rebuild
    from app.core import config

    config.get_settings.cache_clear()
    config.settings = config.get_settings()

    import app.services.llm.selector as selector
    from app.services.llm.providers import OpenAIProvider

    selector._primary_provider = None
    selector._fallback_provider = None

    provider = selector.initialize_provider()

    assert isinstance(provider, OpenAIProvider)
    assert provider.name == "openai"


def test_provider_initialization_fallback_to_stub(monkeypatch):
    """Test provider falls back to stub when nothing is configured."""
    # Force no providers
    monkeypatch.setenv("LOCAL_LLM_BASE_URL", "")
    monkeypatch.setenv("OPENAI_API_KEY", "")

    # Clear cached settings and rebuild
    from app.core import config

    config.get_settings.cache_clear()
    config.settings = config.get_settings()

    import app.services.llm.selector as selector
    from app.services.llm.providers import StubProvider

    selector._primary_provider = None
    selector._fallback_provider = None

    provider = selector.initialize_provider()

    assert isinstance(provider, StubProvider)
    assert provider.name == "stub"
