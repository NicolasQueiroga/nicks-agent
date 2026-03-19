"""LLM provider selection and fallback logic with circuit-breaker protection."""

from collections.abc import AsyncIterator
from typing import Any

from app.core.config import get_settings
from app.core.logging import get_logger
from app.services.llm.base import (
    ChatResponse,
    CircuitOpenError,
    LLMProvider,
    LocalModelUnavailable,
    OpenAIProviderError,
)
from app.services.llm.circuit_breaker import get_circuit_breaker
from app.services.llm.providers import (
    LocalOpenAICompatibleProvider,
    OpenAIProvider,
    StubProvider,
)

logger = get_logger(__name__)

# ── provider exceptions that trigger fallback ────────────────────────
_PROVIDER_ERRORS = (LocalModelUnavailable, OpenAIProviderError, CircuitOpenError)

# ── global provider instances ────────────────────────────────────────
_primary_provider: LLMProvider | None = None
_fallback_provider: LLMProvider | None = None
_stub_provider: StubProvider = StubProvider()


# ── initialisation ───────────────────────────────────────────────────


def initialize_provider() -> LLMProvider:
    """Initialize the LLM provider based on configuration.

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
    """Get the current LLM provider.

    Returns:
        The primary provider, or stub if not initialized
    """
    if _primary_provider is None:
        return initialize_provider()
    return _primary_provider


# ── circuit-breaker helpers ──────────────────────────────────────────


def _check_breaker(provider: LLMProvider) -> None:
    """Raise ``CircuitOpenError`` if *provider*'s circuit is open."""
    breaker = get_circuit_breaker(provider.name)
    breaker.is_available()  # raises CircuitOpenError when open


def _record_success(provider: LLMProvider) -> None:
    get_circuit_breaker(provider.name).record_success()


def _record_failure(provider: LLMProvider) -> None:
    get_circuit_breaker(provider.name).record_failure()


# ── streaming helpers ────────────────────────────────────────────────


async def _try_stream(
    provider: LLMProvider,
    messages: list[dict[str, Any]],
    *,
    final: bool = False,
) -> AsyncIterator[str]:
    """Eagerly start a stream on *provider* (circuit-checked).

    Args:
        provider: The LLM provider to stream from
        messages: Chat messages
        final: If True, use ``stream_chat_final`` (no ``<think>`` tags)

    Returns:
        An async iterator yielding tokens.

    Raises:
        CircuitOpenError, LocalModelUnavailable, OpenAIProviderError,
        StopAsyncIteration — all are retryable via fallback.
    """
    _check_breaker(provider)

    stream = provider.stream_chat_final(messages) if final else provider.stream_chat(messages)
    first_token = await stream.__anext__()

    # First token arrived — provider is alive
    _record_success(provider)

    async def _chain() -> AsyncIterator[str]:
        yield first_token
        async for token in stream:
            yield token

    return _chain()


async def _stream_with_fallback_impl(
    messages: list[dict[str, Any]],
    *,
    final: bool = False,
    log_prefix: str = "llm",
) -> tuple[AsyncIterator[str], str, str]:
    """Shared implementation for both stream selectors."""
    provider = get_provider()

    # -- try primary ---------------------------------------------------
    try:
        iterator = await _try_stream(provider, messages, final=final)
        return iterator, provider.name, provider.model
    except (*_PROVIDER_ERRORS, StopAsyncIteration) as e:
        _record_failure(provider) if not isinstance(e, CircuitOpenError) else None
        logger.warning(f"{log_prefix}_primary_failed", provider=provider.name, error=str(e))
    except Exception as e:
        _record_failure(provider)
        logger.error(f"{log_prefix}_unexpected_error", provider=provider.name, error=str(e))

    # -- try fallback --------------------------------------------------
    if _fallback_provider is not None:
        try:
            iterator = await _try_stream(_fallback_provider, messages, final=final)
            return iterator, _fallback_provider.name, _fallback_provider.model
        except Exception as fallback_err:
            _record_failure(_fallback_provider) if not isinstance(
                fallback_err, CircuitOpenError
            ) else None
            logger.warning(
                f"{log_prefix}_fallback_also_failed",
                provider=_fallback_provider.name,
                error=str(fallback_err),
            )

    # -- stub (never circuit-broken) -----------------------------------
    logger.warning(f"{log_prefix}_using_stub", reason="All providers failed")
    return _stub_provider.stream_chat(messages), _stub_provider.name, _stub_provider.model


# ── public selectors ─────────────────────────────────────────────────


async def stream_with_fallback(
    messages: list[dict[str, Any]],
) -> tuple[AsyncIterator[str], str, str]:
    """Stream chat completion with automatic fallback and circuit breaker.

    If the primary provider's circuit is open, skips directly to fallback.

    Returns:
        Tuple of (token iterator, provider name, model name)
    """
    return await _stream_with_fallback_impl(messages, final=False, log_prefix="llm")


async def stream_final_with_fallback(
    messages: list[dict[str, Any]],
) -> tuple[AsyncIterator[str], str, str]:
    """Stream the final text response (thinking disabled) with fallback.

    Uses ``stream_chat_final`` instead of ``stream_chat`` — this suppresses
    ``<think>`` tags on Qwen3 so the stream is clean.

    Returns:
        Tuple of (token iterator, provider name, model name)
    """
    return await _stream_with_fallback_impl(messages, final=True, log_prefix="llm_stream_final")


async def complete_with_fallback(
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
) -> tuple[ChatResponse, str, str]:
    """Non-streaming chat completion with automatic fallback and circuit breaker.

    Returns:
        Tuple of (ChatResponse, provider name, model name)
    """
    provider = get_provider()

    # -- try primary ---------------------------------------------------
    try:
        _check_breaker(provider)
        response = await provider.chat_complete(messages, tools)
        _record_success(provider)
        return response, provider.name, provider.model
    except (*_PROVIDER_ERRORS,) as e:
        _record_failure(provider) if not isinstance(e, CircuitOpenError) else None
        logger.warning("llm_complete_primary_failed", provider=provider.name, error=str(e))
    except Exception as e:
        _record_failure(provider)
        logger.error("llm_complete_unexpected_error", provider=provider.name, error=str(e))

    # -- try fallback --------------------------------------------------
    if _fallback_provider is not None:
        try:
            _check_breaker(_fallback_provider)
            response = await _fallback_provider.chat_complete(messages, tools)
            _record_success(_fallback_provider)
            return response, _fallback_provider.name, _fallback_provider.model
        except Exception as fallback_err:
            _record_failure(_fallback_provider) if not isinstance(
                fallback_err, CircuitOpenError
            ) else None
            logger.warning(
                "llm_complete_fallback_also_failed",
                provider=_fallback_provider.name,
                error=str(fallback_err),
            )

    # -- stub (never circuit-broken) -----------------------------------
    logger.warning("llm_complete_using_stub", reason="All providers failed")
    response = await _stub_provider.chat_complete(messages)
    return response, _stub_provider.name, _stub_provider.model


# ── accessors ────────────────────────────────────────────────────────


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
