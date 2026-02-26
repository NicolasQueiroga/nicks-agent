"""Base LLM provider interface and exceptions."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any


class LocalModelUnavailable(Exception):
    """Raised when the local LLM endpoint is unavailable."""

    def __init__(self, message: str = "Local model unavailable", cause: Exception | None = None):
        super().__init__(message)
        self.cause = cause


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

    async def health_check(self) -> bool:
        """
        Check if the provider is healthy and ready.

        Returns:
            True if healthy, False otherwise
        """
        return True
