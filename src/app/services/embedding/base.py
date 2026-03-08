"""Base embedding provider interface."""

from abc import ABC, abstractmethod


class EmbeddingUnavailable(Exception):
    """Raised when the embedding endpoint is unavailable."""

    def __init__(
        self, message: str = "Embedding provider unavailable", cause: Exception | None = None
    ):
        super().__init__(message)
        self.cause = cause


class EmbeddingProvider(ABC):
    """
    Abstract base class for embedding providers.

    All providers must implement the embed method that converts
    text into vector representations.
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

    @property
    @abstractmethod
    def dimension(self) -> int:
        """Dimensionality of the output vectors."""
        ...

    @abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]:
        """
        Embed a batch of texts into vectors.

        Args:
            texts: List of strings to embed

        Returns:
            List of embedding vectors (same length as texts)

        Raises:
            EmbeddingUnavailable: If the provider endpoint is unreachable
            Exception: For other provider-specific errors
        """
        ...

    async def embed_single(self, text: str) -> list[float]:
        """
        Embed a single text string.

        Convenience wrapper around embed() for single inputs.

        Args:
            text: String to embed

        Returns:
            Embedding vector
        """
        results = await self.embed([text])
        return results[0]

    async def health_check(self) -> bool:
        """
        Check if the provider is healthy and ready.

        Returns:
            True if healthy, False otherwise
        """
        return True
