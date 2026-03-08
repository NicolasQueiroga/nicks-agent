"""Base LLM provider interface and exceptions."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any


class LocalModelUnavailable(Exception):
    """Raised when the local LLM endpoint is unavailable."""

    def __init__(self, message: str = "Local model unavailable", cause: Exception | None = None):
        super().__init__(message)
        self.cause = cause


@dataclass
class ToolCall:
    """A single tool call requested by the model."""

    id: str
    name: str
    arguments: str  # JSON string of arguments


@dataclass
class ChatResponse:
    """Non-streaming chat completion response.

    Either ``content`` is set (text response) or ``tool_calls`` is non-empty
    (the model wants to invoke tools).  Both can be set simultaneously when
    the model returns text *and* a tool call (rare, but spec-legal).
    """

    content: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)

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

    async def health_check(self) -> bool:
        """
        Check if the provider is healthy and ready.

        Returns:
            True if healthy, False otherwise
        """
        return True
