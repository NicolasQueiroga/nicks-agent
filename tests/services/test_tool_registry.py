"""Tests for tool registry — load, cache, OpenAI format conversion."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.db.models.tool import Tool


def _make_tool(**overrides: object) -> Tool:
    """Create a Tool model instance with sensible defaults."""
    defaults = {
        "id": "tool-1",
        "name": "test_tool",
        "display_name": "Test Tool",
        "description": "A test tool.",
        "parameters_schema": {
            "type": "object",
            "properties": {"x": {"type": "string"}},
            "required": ["x"],
        },
        "tool_type": "memory",
        "is_active": True,
    }
    defaults.update(overrides)
    tool = MagicMock(spec=Tool)
    for k, v in defaults.items():
        setattr(tool, k, v)
    return tool


@pytest.mark.asyncio
async def test_tool_to_openai_format():
    """_tool_to_openai_format produces correct OpenAI function schema."""
    from app.services.tools.registry import _tool_to_openai_format

    tool = _make_tool(name="core_memory_save", description="Save a fact.")
    result = _tool_to_openai_format(tool)

    assert result["type"] == "function"
    assert result["function"]["name"] == "core_memory_save"
    assert result["function"]["description"] == "Save a fact."
    assert result["function"]["parameters"]["type"] == "object"


@pytest.mark.asyncio
async def test_get_active_tools_from_db(mock_redis, mock_db, monkeypatch):
    """get_active_tools loads from DB when cache is empty."""
    from app.services.redis import client as redis_client
    from app.services.tools import registry

    monkeypatch.setattr(redis_client, "get_redis", AsyncMock(return_value=mock_redis))
    monkeypatch.setattr(registry, "get_redis", AsyncMock(return_value=mock_redis))
    mock_redis.get = AsyncMock(return_value=None)  # cache miss

    tool = _make_tool()
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [tool]
    mock_db.execute = AsyncMock(return_value=mock_result)

    tools = await registry.get_active_tools(mock_db)
    assert len(tools) == 1
    assert tools[0]["function"]["name"] == "test_tool"


@pytest.mark.asyncio
async def test_get_active_tools_cache_hit(mock_redis, mock_db, monkeypatch):
    """get_active_tools returns cached data when available."""
    from app.core.json import json_dumps
    from app.services.tools import registry

    cached = [{"type": "function", "function": {"name": "cached_tool"}}]
    mock_redis.get = AsyncMock(return_value=json_dumps(cached))
    monkeypatch.setattr(registry, "get_redis", AsyncMock(return_value=mock_redis))

    tools = await registry.get_active_tools(mock_db)
    assert len(tools) == 1
    assert tools[0]["function"]["name"] == "cached_tool"
    # DB should not have been queried
    mock_db.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_tool_type_map(mock_db):
    """get_tool_type_map returns {name: tool_type} mapping."""
    from app.services.tools import registry

    tools = [
        _make_tool(name="core_memory_save", tool_type="memory"),
        _make_tool(name="recall_memory_search", tool_type="retrieval"),
    ]
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = tools
    mock_db.execute = AsyncMock(return_value=mock_result)

    type_map = await registry.get_tool_type_map(mock_db)
    assert type_map == {
        "core_memory_save": "memory",
        "recall_memory_search": "retrieval",
    }


@pytest.mark.asyncio
async def test_invalidate_tool_cache(mock_redis, monkeypatch):
    """invalidate_tool_cache deletes the Redis cache key."""
    from app.services.tools import registry

    monkeypatch.setattr(registry, "get_redis", AsyncMock(return_value=mock_redis))

    await registry.invalidate_tool_cache()
    mock_redis.delete.assert_awaited_once_with("cache:tools:active")


@pytest.mark.asyncio
async def test_empty_db_returns_empty_list(mock_redis, mock_db, monkeypatch):
    """When no tools exist, get_active_tools returns an empty list."""
    from app.services.tools import registry

    monkeypatch.setattr(registry, "get_redis", AsyncMock(return_value=mock_redis))
    mock_redis.get = AsyncMock(return_value=None)

    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = []
    mock_db.execute = AsyncMock(return_value=mock_result)

    tools = await registry.get_active_tools(mock_db)
    assert tools == []
