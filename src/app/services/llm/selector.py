"""LLM provider selection and fallback logic."""

from collections.abc import AsyncIterator
from typing import Any

from app.core.config import get_settings
from app.core.logging import get_logger
from app.services.llm.base import (
    ChatResponse,
    LLMProvider,
    LocalModelUnavailable,
    OpenAIProviderError,
)
from app.services.llm.providers import (
    LocalOpenAICompatibleProvider,
    OpenAIProvider,
    StubProvider,
)

logger = get_logger(__name__)

# Global provider instances
_primary_provider: LLMProvider | None = None
_fallback_provider: LLMProvider | None = None
_stub_provider: StubProvider = StubProvider()


def initialize_provider() -> LLMProvider:
    """
    Initialize the LLM provider based on configuration.

    Selection logic:
    1. If LOCAL_LLM_BASE_URL is set -> LocalOpenAICompatibleProvider
    2. Else if OPENAI_API_KEY is set -> OpenAIProvider
    3. Else -> StubProvider

    Returns:
        The selected primary provider
    """
    global _primary_provider, _fallback_provider

    settings = get_settings()

    # Determine primary provider
    if settings.has_local_llm:
        _primary_provider = LocalOpenAICompatibleProvider()
        logger.info(
            "llm_provider_selected",
            provider="local",
            model=_primary_provider.model,
            base_url=settings.local_llm_base_url,
        )

        # Set up OpenAI as fallback if available
        if settings.has_openai:
            _fallback_provider = OpenAIProvider()
            logger.info(
                "llm_fallback_configured",
                provider="openai",
                model=_fallback_provider.model,
            )
    elif settings.has_openai:
        _primary_provider = OpenAIProvider()
        logger.info(
            "llm_provider_selected",
            provider="openai",
            model=_primary_provider.model,
        )
    else:
        _primary_provider = _stub_provider
        logger.warning(
            "llm_provider_selected",
            provider="stub",
            message="No LLM configured, using stub provider",
        )

    return _primary_provider


def get_provider() -> LLMProvider:
    """
    Get the current LLM provider.

    Returns:
        The primary provider, or stub if not initialized
    """
    if _primary_provider is None:
        return initialize_provider()
    return _primary_provider


async def stream_with_fallback(
    messages: list[dict[str, Any]],
) -> tuple[AsyncIterator[str], str, str]:
    """
    Stream chat completion with automatic fallback.

    If the primary provider fails, falls back to OpenAI (if configured)
    or the stub provider.

    Args:
        messages: List of message dicts

    Returns:
        Tuple of (token iterator, provider name, model name)
    """
    provider = get_provider()

    async def _try_stream(p: LLMProvider) -> AsyncIterator[str]:
        """Eagerly start the stream to detect connection errors early."""
        stream = p.stream_chat(messages)
        # Pull the first token to force the connection attempt
        first_token = await stream.__anext__()

        async def _chain() -> AsyncIterator[str]:
            yield first_token
            async for token in stream:
                yield token

        return _chain()

    try:
        iterator = await _try_stream(provider)
        return iterator, provider.name, provider.model

    except (LocalModelUnavailable, OpenAIProviderError, StopAsyncIteration) as e:
        logger.warning(
            "llm_primary_failed",
            provider=provider.name,
            error=str(e),
        )

        # Try fallback
        if _fallback_provider is not None:
            logger.info("llm_fallback_activated", provider=_fallback_provider.name)
            try:
                iterator = await _try_stream(_fallback_provider)
                return iterator, _fallback_provider.name, _fallback_provider.model
            except Exception as fallback_err:
                logger.warning(
                    "llm_fallback_also_failed",
                    provider=_fallback_provider.name,
                    error=str(fallback_err),
                )

        # Use stub as last resort
        logger.warning("llm_using_stub", reason="No fallback configured or fallback failed")
        return _stub_provider.stream_chat(messages), _stub_provider.name, _stub_provider.model

    except Exception as e:
        logger.error(
            "llm_unexpected_error",
            provider=provider.name,
            error=str(e),
        )

        # For unexpected errors, also try fallback chain
        if _fallback_provider is not None:
            try:
                iterator = await _try_stream(_fallback_provider)
                return iterator, _fallback_provider.name, _fallback_provider.model
            except Exception as fallback_err:
                logger.warning(
                    "llm_unexpected_fallback_also_failed",
                    provider=_fallback_provider.name,
                    error=str(fallback_err),
                )

        return _stub_provider.stream_chat(messages), _stub_provider.name, _stub_provider.model


async def stream_final_with_fallback(
    messages: list[dict[str, Any]],
) -> tuple[AsyncIterator[str], str, str]:
    """Stream the final text response (thinking disabled) with automatic fallback.

    Uses ``stream_chat_final`` instead of ``stream_chat`` — this suppresses
    ``<think>`` tags on Qwen3 so the stream is clean.

    Returns:
        Tuple of (token iterator, provider name, model name)
    """
    provider = get_provider()

    async def _try_stream(p: LLMProvider) -> AsyncIterator[str]:
        """Eagerly start the stream to detect connection errors early."""
        stream = p.stream_chat_final(messages)
        first_token = await stream.__anext__()

        async def _chain() -> AsyncIterator[str]:
            yield first_token
            async for token in stream:
                yield token

        return _chain()

    try:
        iterator = await _try_stream(provider)
        return iterator, provider.name, provider.model

    except (LocalModelUnavailable, OpenAIProviderError, StopAsyncIteration) as e:
        logger.warning(
            "llm_stream_final_primary_failed",
            provider=provider.name,
            error=str(e),
        )

        # Try fallback
        if _fallback_provider is not None:
            logger.info("llm_stream_final_fallback_activated", provider=_fallback_provider.name)
            try:
                iterator = await _try_stream(_fallback_provider)
                return iterator, _fallback_provider.name, _fallback_provider.model
            except Exception as fallback_err:
                logger.warning(
                    "llm_stream_final_fallback_also_failed",
                    provider=_fallback_provider.name,
                    error=str(fallback_err),
                )

        # Use stub as last resort
        logger.warning("llm_stream_final_using_stub", reason="All providers failed")
        return _stub_provider.stream_chat(messages), _stub_provider.name, _stub_provider.model

    except Exception as e:
        logger.error(
            "llm_stream_final_unexpected_error",
            provider=provider.name,
            error=str(e),
        )

        if _fallback_provider is not None:
            try:
                iterator = await _try_stream(_fallback_provider)
                return iterator, _fallback_provider.name, _fallback_provider.model
            except Exception as fallback_err:
                logger.warning(
                    "llm_stream_final_unexpected_fallback_failed",
                    provider=_fallback_provider.name,
                    error=str(fallback_err),
                )

        return _stub_provider.stream_chat(messages), _stub_provider.name, _stub_provider.model


async def complete_with_fallback(
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
) -> tuple[ChatResponse, str, str]:
    """Non-streaming chat completion with automatic fallback.

    Mirrors ``stream_with_fallback`` but returns a full ``ChatResponse``
    (with optional tool calls) instead of a token iterator.

    Returns:
        Tuple of (ChatResponse, provider name, model name)
    """
    provider = get_provider()

    try:
        response = await provider.chat_complete(messages, tools)
        return response, provider.name, provider.model

    except (LocalModelUnavailable, OpenAIProviderError) as e:
        logger.warning(
            "llm_complete_primary_failed",
            provider=provider.name,
            error=str(e),
        )

        # Try fallback
        if _fallback_provider is not None:
            logger.info("llm_complete_fallback_activated", provider=_fallback_provider.name)
            try:
                response = await _fallback_provider.chat_complete(messages, tools)
                return response, _fallback_provider.name, _fallback_provider.model
            except Exception as fallback_err:
                logger.warning(
                    "llm_complete_fallback_also_failed",
                    provider=_fallback_provider.name,
                    error=str(fallback_err),
                )

        # Stub as last resort (no tool support)
        logger.warning("llm_complete_using_stub", reason="All providers failed")
        response = await _stub_provider.chat_complete(messages)
        return response, _stub_provider.name, _stub_provider.model

    except Exception as e:
        logger.error(
            "llm_complete_unexpected_error",
            provider=provider.name,
            error=str(e),
        )

        if _fallback_provider is not None:
            try:
                response = await _fallback_provider.chat_complete(messages, tools)
                return response, _fallback_provider.name, _fallback_provider.model
            except Exception as fallback_err:
                logger.warning(
                    "llm_complete_unexpected_fallback_failed",
                    provider=_fallback_provider.name,
                    error=str(fallback_err),
                )

        response = await _stub_provider.chat_complete(messages)
        return response, _stub_provider.name, _stub_provider.model


def get_fallback_provider() -> LLMProvider | None:
    """Get the fallback provider (if configured)."""
    return _fallback_provider


def get_stub_provider() -> LLMProvider:
    """Get the stub provider (always available)."""
    return _stub_provider


async def close_providers() -> None:
    """Close all provider connections."""
    global _primary_provider, _fallback_provider

    if _primary_provider and hasattr(_primary_provider, "close"):
        await _primary_provider.close()

    if _fallback_provider and hasattr(_fallback_provider, "close"):
        await _fallback_provider.close()

    _primary_provider = None
    _fallback_provider = None

    logger.info("llm_providers_closed")
