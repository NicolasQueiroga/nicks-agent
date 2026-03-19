"""Integration tests: selector.py respects circuit breaker state."""

from unittest.mock import AsyncMock, patch

import pytest

from app.services.llm.base import ChatResponse, LocalModelUnavailable
from app.services.llm.circuit_breaker import get_circuit_breaker, reset_all_breakers


@pytest.fixture(autouse=True)
def _clean_breakers():
    reset_all_breakers()
    yield
    reset_all_breakers()


@pytest.fixture
def _mock_providers():
    """Patch global providers in selector module."""
    primary = AsyncMock()
    primary.name = "local"
    primary.model = "qwen3-4b"

    fallback = AsyncMock()
    fallback.name = "openai"
    fallback.model = "gpt-5-mini"

    stub = AsyncMock()
    stub.name = "stub"
    stub.model = "stub"

    with (
        patch("app.services.llm.selector._primary_provider", primary),
        patch("app.services.llm.selector._fallback_provider", fallback),
        patch("app.services.llm.selector._stub_provider", stub),
    ):
        yield primary, fallback, stub


@pytest.mark.asyncio
async def test_complete_falls_through_on_open_circuit(_mock_providers):
    """When primary circuit is OPEN, complete goes directly to fallback."""
    primary, fallback, _stub = _mock_providers

    # Open the primary circuit
    breaker = get_circuit_breaker("local")
    for _ in range(3):
        breaker.record_failure()
    assert breaker.state == "open"

    # Fallback returns a normal response
    fallback.chat_complete = AsyncMock(return_value=ChatResponse(content="from fallback"))

    from app.services.llm.selector import complete_with_fallback

    response, provider, model = await complete_with_fallback([{"role": "user", "content": "hi"}])

    assert response.content == "from fallback"
    assert provider == "openai"
    # Primary's chat_complete should never have been called
    primary.chat_complete.assert_not_called()


@pytest.mark.asyncio
async def test_complete_uses_stub_when_all_open(_mock_providers):
    """When both primary and fallback circuits are OPEN, uses stub."""
    primary, fallback, stub = _mock_providers

    for name in ("local", "openai"):
        breaker = get_circuit_breaker(name)
        for _ in range(3):
            breaker.record_failure()

    stub.chat_complete = AsyncMock(return_value=ChatResponse(content="from stub"))

    from app.services.llm.selector import complete_with_fallback

    response, provider, model = await complete_with_fallback([{"role": "user", "content": "hi"}])

    assert response.content == "from stub"
    assert provider == "stub"
    primary.chat_complete.assert_not_called()
    fallback.chat_complete.assert_not_called()


@pytest.mark.asyncio
async def test_circuit_records_failure_on_local_unavailable(_mock_providers):
    """LocalModelUnavailable from primary increments its breaker."""
    primary, fallback, _stub = _mock_providers

    primary.chat_complete = AsyncMock(side_effect=LocalModelUnavailable("down"))
    fallback.chat_complete = AsyncMock(return_value=ChatResponse(content="fallback"))

    from app.services.llm.selector import complete_with_fallback

    response, provider, _model = await complete_with_fallback([{"role": "user", "content": "hi"}])

    assert provider == "openai"
    breaker = get_circuit_breaker("local")
    assert breaker.failure_count == 1


@pytest.mark.asyncio
async def test_circuit_records_success_on_call(_mock_providers):
    """Successful call resets the primary breaker."""
    primary, _fallback, _stub = _mock_providers

    # Give it 2 prior failures
    breaker = get_circuit_breaker("local")
    breaker.record_failure()
    breaker.record_failure()
    assert breaker.failure_count == 2

    primary.chat_complete = AsyncMock(return_value=ChatResponse(content="ok"))

    from app.services.llm.selector import complete_with_fallback

    response, provider, _model = await complete_with_fallback([{"role": "user", "content": "hi"}])

    assert provider == "local"
    assert breaker.failure_count == 0


@pytest.mark.asyncio
async def test_stream_skips_open_primary(_mock_providers):
    """stream_with_fallback skips open primary, streams from fallback."""
    primary, fallback, _stub = _mock_providers

    # Open the primary circuit
    breaker = get_circuit_breaker("local")
    for _ in range(3):
        breaker.record_failure()

    async def mock_stream(_messages):
        yield "hello "
        yield "world"

    fallback.stream_chat = mock_stream

    from app.services.llm.selector import stream_with_fallback

    iterator, provider, _model = await stream_with_fallback([{"role": "user", "content": "hi"}])

    assert provider == "openai"
    tokens = [t async for t in iterator]
    assert "".join(tokens) == "hello world"
