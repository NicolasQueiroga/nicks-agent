"""LLM provider implementations."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.json import json_loads
from app.core.logging import get_logger
from app.services.llm.base import ChatResponse, LLMProvider, LocalModelUnavailable, ToolCall

logger = get_logger(__name__)


def _parse_chat_response(data: dict[str, Any]) -> ChatResponse:
    """Parse an OpenAI-compatible /chat/completions response into ChatResponse."""
    choice = data.get("choices", [{}])[0]
    message = choice.get("message", {})

    content = message.get("content")
    tool_calls: list[ToolCall] = []

    for tc in message.get("tool_calls", []):
        func = tc.get("function", {})
        tool_calls.append(
            ToolCall(
                id=tc.get("id", ""),
                name=func.get("name", ""),
                arguments=func.get("arguments", "{}"),
            )
        )

    return ChatResponse(content=content, tool_calls=tool_calls)


class LocalOpenAICompatibleProvider(LLMProvider):
    """
    Provider for local OpenAI-compatible endpoints.

    Supports:
    - Ollama (with /v1 endpoint)
    - LM Studio
    - vLLM
    - Any OpenAI-compatible local server
    """

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        timeout: int | None = None,
    ):
        _settings = get_settings()
        self._base_url = (base_url or _settings.local_llm_base_url or "").rstrip("/")
        self._model = model or _settings.local_llm_model
        self._timeout = timeout or _settings.local_llm_timeout
        self._client: httpx.AsyncClient | None = None

    @property
    def name(self) -> str:
        return "local"

    @property
    def model(self) -> str:
        return self._model

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self._base_url,
                timeout=httpx.Timeout(self._timeout, connect=10.0),
                limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
            )
        return self._client

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    async def health_check(self) -> bool:
        """Check if the local endpoint is reachable."""
        try:
            client = await self._get_client()
            response = await client.get("/models", timeout=5.0)
            return response.status_code == 200
        except Exception:
            return False

    async def stream_chat(
        self,
        messages: list[dict[str, Any]],
    ) -> AsyncIterator[str]:
        """
        Stream chat completion from local OpenAI-compatible endpoint.

        Uses the /chat/completions endpoint with streaming enabled.
        """
        client = await self._get_client()

        payload = {
            "model": self._model,
            "messages": messages,
            "stream": True,
        }

        try:
            async with client.stream(
                "POST",
                "/chat/completions",
                json=payload,
                headers={"Content-Type": "application/json"},
            ) as response:
                if response.status_code != 200:
                    error_text = await response.aread()
                    raise LocalModelUnavailable(
                        f"Local model returned {response.status_code}: {error_text.decode()}"
                    )

                async for line in response.aiter_lines():
                    if not line:
                        continue
                    if line.startswith("data: "):
                        data = line[6:]
                        if data == "[DONE]":
                            break
                        try:
                            chunk = json_loads(data)
                            delta = chunk.get("choices", [{}])[0].get("delta", {})
                            content = delta.get("content")
                            if content:
                                yield content
                        except Exception:
                            continue

        except httpx.ConnectError as e:
            raise LocalModelUnavailable(f"Cannot connect to {self._base_url}", cause=e)
        except httpx.TimeoutException as e:
            raise LocalModelUnavailable(f"Timeout connecting to {self._base_url}", cause=e)
        except httpx.HTTPError as e:
            raise LocalModelUnavailable(f"HTTP error: {e}", cause=e)

    async def chat_complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResponse:
        """Non-streaming chat completion with optional tool calling."""
        client = await self._get_client()

        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools

        try:
            response = await client.post(
                "/chat/completions",
                json=payload,
                headers={"Content-Type": "application/json"},
            )
            if response.status_code != 200:
                raise LocalModelUnavailable(
                    f"Local model returned {response.status_code}: {response.text}"
                )

            data = json_loads(response.content)
            return _parse_chat_response(data)

        except httpx.ConnectError as e:
            raise LocalModelUnavailable(f"Cannot connect to {self._base_url}", cause=e)
        except httpx.TimeoutException as e:
            raise LocalModelUnavailable(f"Timeout connecting to {self._base_url}", cause=e)
        except httpx.HTTPError as e:
            raise LocalModelUnavailable(f"HTTP error: {e}", cause=e)


class OpenAIProvider(LLMProvider):
    """
    Provider for OpenAI API.

    Used as a fallback when local models are unavailable.
    """

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
    ):
        _settings = get_settings()
        self._api_key = api_key or _settings.openai_api_key
        self._model = model or _settings.openai_model
        self._client: httpx.AsyncClient | None = None

        if not self._api_key:
            raise ValueError("OpenAI API key is required")

    @property
    def name(self) -> str:
        return "openai"

    @property
    def model(self) -> str:
        return self._model

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url="https://api.openai.com/v1",
                timeout=httpx.Timeout(60.0, connect=10.0),
                limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
            )
        return self._client

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    async def stream_chat(
        self,
        messages: list[dict[str, Any]],
    ) -> AsyncIterator[str]:
        """Stream chat completion from OpenAI API."""
        client = await self._get_client()

        payload = {
            "model": self._model,
            "messages": messages,
            "stream": True,
        }

        async with client.stream(
            "POST",
            "/chat/completions",
            json=payload,
        ) as response:
            if response.status_code != 200:
                error_text = await response.aread()
                raise Exception(f"OpenAI API error {response.status_code}: {error_text.decode()}")

            async for line in response.aiter_lines():
                if not line:
                    continue
                if line.startswith("data: "):
                    data = line[6:]
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json_loads(data)
                        delta = chunk.get("choices", [{}])[0].get("delta", {})
                        content = delta.get("content")
                        if content:
                            yield content
                    except Exception:
                        continue

    async def chat_complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResponse:
        """Non-streaming chat completion with optional tool calling."""
        client = await self._get_client()

        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools

        response = await client.post("/chat/completions", json=payload)
        if response.status_code != 200:
            raise Exception(f"OpenAI API error {response.status_code}: {response.text}")

        data = json_loads(response.content)
        return _parse_chat_response(data)


class StubProvider(LLMProvider):
    """
    Stub provider that returns deterministic canned responses.

    Always available, used for testing and offline development.
    """

    CANNED_RESPONSE = (
        "I'm currently running in stub mode because no LLM provider is configured. "
        "To enable real responses, either:\n\n"
        "1. Set LOCAL_LLM_BASE_URL to point to a local model server (Ollama, LM Studio, etc.)\n"
        "2. Set OPENAI_API_KEY for OpenAI API access\n\n"
        "For now, I'll echo back what you said and provide this helpful message. "
        "Your message was received and processed successfully!"
    )

    def __init__(self, delay_per_token: float = 0.02):
        """
        Initialize stub provider.

        Args:
            delay_per_token: Simulated delay between tokens in seconds
        """
        self._delay = delay_per_token

    @property
    def name(self) -> str:
        return "stub"

    @property
    def model(self) -> str:
        return "stub-v1"

    async def stream_chat(
        self,
        messages: list[dict[str, Any]],
    ) -> AsyncIterator[str]:
        """
        Stream a canned response token by token.

        Simulates realistic streaming behavior with small delays.
        """
        # Get the last user message for context
        last_user_msg = ""
        for msg in reversed(messages):
            if msg.get("role") == "user":
                last_user_msg = msg.get("content", "")[:100]
                break

        response = self.CANNED_RESPONSE
        if last_user_msg:
            response = f'You said: "{last_user_msg}"\n\n{response}'

        # Stream word by word with small delays
        words = response.split(" ")
        for i, word in enumerate(words):
            if i > 0:
                yield " "
            yield word
            await asyncio.sleep(self._delay)
