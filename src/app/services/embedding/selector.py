"""Embedding provider selection logic."""

from app.core.config import get_settings
from app.core.logging import get_logger
from app.services.embedding.base import EmbeddingProvider
from app.services.embedding.providers import (
    OpenAICompatibleEmbeddingProvider,
    StubEmbeddingProvider,
)

logger = get_logger(__name__)

# Global provider instance
_embedding_provider: EmbeddingProvider | None = None
_stub_provider: StubEmbeddingProvider = StubEmbeddingProvider()


def initialize_embedding_provider() -> EmbeddingProvider:
    """
    Initialize the embedding provider based on configuration.

    Selection logic:
    1. If EMBEDDING_BASE_URL is set -> OpenAICompatibleEmbeddingProvider
    2. Else                         -> StubEmbeddingProvider (warn)

    Returns:
        The selected embedding provider
    """
    global _embedding_provider

    settings = get_settings()

    if settings.has_embedding_server:
        _embedding_provider = OpenAICompatibleEmbeddingProvider()
        logger.info(
            "embedding_provider_selected",
            provider="openai_compatible",
            base_url=settings.embedding_base_url,
            model=_embedding_provider.model,
            dimension=_embedding_provider.dimension,
        )
    else:
        _embedding_provider = _stub_provider
        logger.warning(
            "embedding_provider_selected",
            provider="stub",
            message="No embedding server configured (EMBEDDING_BASE_URL not set), using stub provider",
        )

    return _embedding_provider


def get_embedding_provider() -> EmbeddingProvider:
    """
    Get the current embedding provider.

    Returns:
        The embedding provider, or stub if not initialized
    """
    if _embedding_provider is None:
        return initialize_embedding_provider()
    return _embedding_provider


def get_stub_embedding_provider() -> StubEmbeddingProvider:
    """Get the stub embedding provider (always available)."""
    return _stub_provider


async def close_embedding_provider() -> None:
    """Close the embedding provider connection."""
    global _embedding_provider

    if _embedding_provider and hasattr(_embedding_provider, "close"):
        await _embedding_provider.close()

    _embedding_provider = None
    logger.info("embedding_provider_closed")
