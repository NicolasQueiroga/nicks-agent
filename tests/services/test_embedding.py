"""Tests for embedding providers."""

import pytest

from app.services.embedding.base import EmbeddingProvider, EmbeddingUnavailable
from app.services.embedding.providers import (
    OpenAICompatibleEmbeddingProvider,
    StubEmbeddingProvider,
)

# --- Stub provider tests ---


@pytest.mark.asyncio
async def test_stub_provider_embed_single():
    """Test that stub provider returns a zero vector."""
    provider = StubEmbeddingProvider(dimension=768)

    result = await provider.embed_single("Hello world")

    assert isinstance(result, list)
    assert len(result) == 768
    assert all(v == 0.0 for v in result)


@pytest.mark.asyncio
async def test_stub_provider_embed_batch():
    """Test that stub provider returns correct number of vectors."""
    provider = StubEmbeddingProvider(dimension=768)

    texts = ["Hello", "World", "Test"]
    results = await provider.embed(texts)

    assert len(results) == 3
    for vec in results:
        assert len(vec) == 768
        assert all(v == 0.0 for v in vec)


@pytest.mark.asyncio
async def test_stub_provider_embed_empty():
    """Test that stub provider handles empty input."""
    provider = StubEmbeddingProvider(dimension=768)

    results = await provider.embed([])

    assert results == []


@pytest.mark.asyncio
async def test_stub_provider_properties():
    """Test stub provider metadata properties."""
    provider = StubEmbeddingProvider(dimension=768)

    assert provider.name == "stub"
    assert provider.model == "stub-embed-v1"
    assert provider.dimension == 768


@pytest.mark.asyncio
async def test_stub_provider_is_embedding_provider():
    """Test that stub provider implements the ABC."""
    provider = StubEmbeddingProvider()

    assert isinstance(provider, EmbeddingProvider)


# --- OpenAI-compatible provider tests (without real server) ---


@pytest.mark.asyncio
async def test_openai_compat_provider_unavailable_raises():
    """Test that provider raises EmbeddingUnavailable when endpoint is unreachable."""
    provider = OpenAICompatibleEmbeddingProvider(
        base_url="http://localhost:19999",
        model="nomic-embed-text",
        dimension=768,
    )

    with pytest.raises(EmbeddingUnavailable):
        await provider.embed(["Hello"])

    await provider.close()


@pytest.mark.asyncio
async def test_openai_compat_provider_properties():
    """Test provider metadata properties."""
    provider = OpenAICompatibleEmbeddingProvider(
        base_url="http://localhost:8200/v1",
        model="nomic-embed-text",
        dimension=768,
    )

    assert provider.name == "openai_compatible"
    assert provider.model == "nomic-embed-text"
    assert provider.dimension == 768

    await provider.close()


@pytest.mark.asyncio
async def test_openai_compat_provider_health_check_unreachable():
    """Test health check returns False when server is unreachable."""
    provider = OpenAICompatibleEmbeddingProvider(
        base_url="http://localhost:19999",
        model="nomic-embed-text",
        dimension=768,
    )

    is_healthy = await provider.health_check()
    assert is_healthy is False

    await provider.close()


@pytest.mark.asyncio
async def test_openai_compat_provider_is_embedding_provider():
    """Test that provider implements the ABC."""
    provider = OpenAICompatibleEmbeddingProvider(
        base_url="http://localhost:8200/v1",
        model="nomic-embed-text",
        dimension=768,
    )

    assert isinstance(provider, EmbeddingProvider)

    await provider.close()


@pytest.mark.asyncio
async def test_openai_compat_provider_preserves_base_url():
    """Test that provider stores base URL correctly (no trailing slash)."""
    provider = OpenAICompatibleEmbeddingProvider(
        base_url="http://localhost:8200/v1/",
        model="nomic-embed-text",
        dimension=768,
    )

    assert provider._base_url == "http://localhost:8200/v1"

    await provider.close()


# --- Selector tests ---


def test_selector_initializes_stub_when_no_embedding_url(monkeypatch):
    """Test selector falls back to stub when EMBEDDING_BASE_URL is not set."""
    monkeypatch.setenv("EMBEDDING_BASE_URL", "")

    from app.core.config import get_settings

    get_settings.cache_clear()

    import app.services.embedding.selector as selector

    selector._embedding_provider = None

    provider = selector.initialize_embedding_provider()

    assert isinstance(provider, StubEmbeddingProvider)
    assert provider.name == "stub"


def test_selector_initializes_openai_compat_when_configured(monkeypatch):
    """Test selector picks OpenAICompatibleEmbeddingProvider when EMBEDDING_BASE_URL is set."""
    monkeypatch.setenv("EMBEDDING_BASE_URL", "http://localhost:8200/v1")
    monkeypatch.setenv("EMBEDDING_MODEL", "nomic-embed-text")
    monkeypatch.setenv("EMBEDDING_DIMENSION", "768")

    from app.core.config import get_settings

    get_settings.cache_clear()

    import app.services.embedding.selector as selector

    selector._embedding_provider = None

    provider = selector.initialize_embedding_provider()

    assert isinstance(provider, OpenAICompatibleEmbeddingProvider)
    assert provider.name == "openai_compatible"
    assert provider.model == "nomic-embed-text"
    assert provider.dimension == 768


def test_selector_get_provider_auto_initializes():
    """Test get_embedding_provider auto-initializes if not set."""
    import app.services.embedding.selector as selector

    selector._embedding_provider = None

    provider = selector.get_embedding_provider()

    assert isinstance(provider, EmbeddingProvider)


def test_selector_get_stub_always_available():
    """Test get_stub_embedding_provider always returns a provider."""
    import app.services.embedding.selector as selector

    provider = selector.get_stub_embedding_provider()

    assert isinstance(provider, StubEmbeddingProvider)
