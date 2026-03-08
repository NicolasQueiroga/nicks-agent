"""Embedding provider implementations."""

from typing import Any
from urllib.parse import urlparse

import httpx

from app.core.config import get_settings
from app.core.json import json_loads
from app.core.logging import get_logger
from app.services.embedding.base import EmbeddingProvider, EmbeddingUnavailable

logger = get_logger(__name__)


class OpenAICompatibleEmbeddingProvider(EmbeddingProvider):
    """
    Embedding provider using any OpenAI-compatible /v1/embeddings endpoint.

    Works with:
    - Custom MLX embedding server (local Apple Silicon dev)
    - vLLM with embedding models (production GPU)
    - Ollama /v1/embeddings (OpenAI-compat mode)
    - Any server implementing the OpenAI embeddings API spec
    """

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        dimension: int | None = None,
    ):
        _settings = get_settings()
        raw_url = base_url or _settings.embedding_base_url or ""
        self._base_url = raw_url.rstrip("/")  # e.g. "http://localhost:8200/v1"
        # Host root for non-versioned endpoints like /health
        parsed = urlparse(self._base_url)
        self._host_url = f"{parsed.scheme}://{parsed.netloc}"
        self._model = model or _settings.embedding_model
        self._dimension = dimension or _settings.embedding_dimension
        self._client: httpx.AsyncClient | None = None

    @property
    def name(self) -> str:
        return "openai_compatible"

    @property
    def model(self) -> str:
        return self._model

    @property
    def dimension(self) -> int:
        return self._dimension

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            # No base_url — httpx path-merging with a versioned base_url like
            # "http://host/v1" produces double-prefix bugs (/v1v1/embeddings).
            # Use explicit full URLs in every request instead.
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(60.0, connect=10.0),
                limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
            )
        return self._client

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    async def health_check(self) -> bool:
        """Check if the embedding server is reachable via GET /health."""
        try:
            client = await self._get_client()
            response = await client.get(f"{self._host_url}/health", timeout=5.0)
            return response.status_code == 200
        except Exception:
            return False

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """
        Embed texts using the OpenAI-compatible /v1/embeddings endpoint.

        Payload: {"model": "...", "input": [...]}
        Response: {"data": [{"index": 0, "embedding": [...]}, ...]}
        """
        if not texts:
            return []

        client = await self._get_client()

        payload: dict[str, Any] = {
            "model": self._model,
            "input": texts,
        }

        try:
            response = await client.post(
                f"{self._base_url}/embeddings",
                json=payload,
                headers={"Content-Type": "application/json"},
            )

            if response.status_code != 200:
                error_text = response.text
                raise EmbeddingUnavailable(
                    f"Embedding server returned {response.status_code}: {error_text}"
                )

            data: dict[str, Any] = json_loads(response.content)
            items: list[dict[str, Any]] = data.get("data", [])

            if len(items) != len(texts):
                raise EmbeddingUnavailable(f"Expected {len(texts)} embeddings, got {len(items)}")

            # Sort by index to guarantee order matches input
            items.sort(key=lambda x: x["index"])
            embeddings: list[list[float]] = [item["embedding"] for item in items]

            return embeddings

        except EmbeddingUnavailable:
            raise
        except httpx.ConnectError as e:
            raise EmbeddingUnavailable(
                f"Cannot connect to embedding server at {self._base_url}", cause=e
            )
        except httpx.TimeoutException as e:
            raise EmbeddingUnavailable(
                f"Timeout connecting to embedding server at {self._base_url}", cause=e
            )
        except httpx.HTTPError as e:
            raise EmbeddingUnavailable(f"HTTP error: {e}", cause=e)


class StubEmbeddingProvider(EmbeddingProvider):
    """
    Stub provider that returns zero vectors for testing.

    Always available, used for tests and offline development.
    """

    def __init__(self, dimension: int | None = None):
        _settings = get_settings()
        self._dimension = dimension or _settings.embedding_dimension

    @property
    def name(self) -> str:
        return "stub"

    @property
    def model(self) -> str:
        return "stub-embed-v1"

    @property
    def dimension(self) -> int:
        return self._dimension

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Return zero vectors for all inputs."""
        return [[0.0] * self._dimension for _ in texts]
