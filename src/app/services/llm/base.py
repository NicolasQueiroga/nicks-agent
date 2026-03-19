"""Base LLM provider interface and exceptions."""

import re
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any


class LocalModelUnavailable(Exception):
    """Raised when the local LLM endpoint is unavailable."""

    def __init__(self, message: str = "Local model unavailable", cause: Exception | None = None):
        super().__init__(message)
        self.cause = cause


class OpenAIProviderError(Exception):
    """Raised when the OpenAI API returns an error (auth, rate limit, etc.)."""

    def __init__(
        self,
        message: str = "OpenAI API error",
        status_code: int | None = None,
        cause: Exception | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.cause = cause


class CircuitOpenError(Exception):
    """Raised when a provider's circuit breaker is in the OPEN state."""

    def __init__(self, message: str = "Circuit breaker is open", provider: str = "unknown"):
        super().__init__(message)
        self.provider = provider


def strip_thinking_tags(content: str) -> tuple[str, list[str]]:
    """Strip ``<think>...</think>`` blocks from LLM output.

    Handles both properly closed and unclosed ``<think>`` tags (e.g. when the
    model is interrupted or produces a single thinking block without closing).

    This is model-agnostic: works with Qwen3, DeepSeek-R1, or any model that
    uses ``<think>`` tags.  Models that don't produce these tags pass through
    unchanged.

    Returns:
        (clean_content, traces) -- the cleaned text and a list of extracted
        thinking-block contents.
    """
    traces: list[str] = []

    # Extract closed blocks first
    closed_matches = re.findall(r"<think>(.*?)</think>", content, flags=re.DOTALL)
    traces.extend(closed_matches)
    clean = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL)

    # Handle unclosed <think> -- everything from <think> to end of string
    unclosed = re.search(r"<think>(.*)", clean, flags=re.DOTALL)
    if unclosed:
        traces.append(unclosed.group(1))
        clean = clean[: unclosed.start()]

    return clean.strip(), traces


@dataclass
class ToolCall:
    """A single tool call requested by the model."""

    id: str
    name: str
    arguments: str  # JSON string of arguments


@dataclass
class ChatResponse:
    """Non-streaming chat completion response.

    ``content`` is always clean (thinking tags stripped).
    ``thinking`` contains any extracted ``<think>`` traces.
    ``tool_calls`` is non-empty when the model wants to invoke tools.
    """

    content: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    thinking: list[str] = field(default_factory=list)

    @property
    def has_tool_calls(self) -> bool:
        return len(self.tool_calls) > 0


class LLMProvider(ABC):
    """
    Abstract base class for LLM providers.

    All providers must implement the stream_chat method that yields
    tokens as they are generated.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable name of the provider."""
        ...

    @property
    @abstractmethod
    def model(self) -> str:
        """Model identifier being used."""
        ...

    @abstractmethod
    async def stream_chat(
        self,
        messages: list[dict[str, Any]],
    ) -> AsyncIterator[str]:
        """
        Stream chat completion tokens.

        Args:
            messages: List of message dicts with 'role' and 'content' keys

        Yields:
            Individual tokens/chunks as they are generated

        Raises:
            LocalModelUnavailable: If the local model endpoint is unreachable
            Exception: For other provider-specific errors
        """
        ...

    async def chat_complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,  # noqa: ARG002
    ) -> ChatResponse:
        """
        Non-streaming chat completion with optional tool/function calling.

        The default implementation collects the full streaming response into
        a single ``ChatResponse``.  Providers that support native function
        calling (OpenAI-compatible) should override this method to pass
        ``tools`` to the API and parse tool calls from the response.

        Args:
            messages: List of message dicts with 'role' and 'content' keys
            tools: Optional list of tool definitions in OpenAI function calling format

        Returns:
            ChatResponse with either text content or tool calls
        """
        # Default: stream and collect (no tool support)
        content_parts: list[str] = []
        async for token in self.stream_chat(messages):
            content_parts.append(token)
        return ChatResponse(content="".join(content_parts))

    @property
    def supports_native_thinking(self) -> bool:
        """Whether this provider embeds reasoning in ``<think>`` tags or ``reasoning_content``.

        When ``True``, the generator uses the already-buffered ``ChatResponse.content``
        (word-by-word) instead of making a second streaming call for the final response.
        """
        return False

    async def stream_chat_final(
        self,
        messages: list[dict[str, Any]],
    ) -> AsyncIterator[str]:
        """Stream the final text response with thinking disabled.

        Used after tool-calling iterations to stream the composing response live.
        The default delegates to ``stream_chat``.  Providers that inject
        ``chat_template_kwargs`` for reasoning should override this to suppress
        thinking tags in the output.
        """
        async for token in self.stream_chat(messages):
            yield token

    async def health_check(self) -> bool:
        """
        Check if the provider is healthy and ready.

        Returns:
            True if healthy, False otherwise
        """
        return True
