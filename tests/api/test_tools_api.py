"""Tests for admin tool CRUD API."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.db.models.tool import Tool


def _make_tool_row(**overrides: object) -> Tool:
    """Create a mock Tool row."""
    from datetime import UTC, datetime

    defaults = {
        "id": "tool-1",
        "name": "test_tool",
        "display_name": "Test Tool",
        "description": "A test tool.",
        "parameters_schema": {"type": "object", "properties": {}},
        "tool_type": "memory",
        "is_active": True,
        "created_at": datetime(2026, 1, 1, tzinfo=UTC),
        "updated_at": datetime(2026, 1, 1, tzinfo=UTC),
    }
    defaults.update(overrides)
    tool = MagicMock(spec=Tool)
    for k, v in defaults.items():
        setattr(tool, k, v)
    return tool


@pytest.mark.asyncio
async def test_list_tools(mock_db, monkeypatch):
    """GET /v1/admin/tools returns list of tools."""
    from app.api.routes.tools import list_tools

    tools = [_make_tool_row(name="core_memory_save"), _make_tool_row(name="core_memory_remove")]
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = tools
    mock_db.execute = AsyncMock(return_value=mock_result)

    monkeypatch.setattr("app.api.routes.tools.is_admin_key", lambda _: True)

    result = await list_tools(db=mock_db, api_key="test-api-key", is_active=None)
    assert len(result) == 2


@pytest.mark.asyncio
async def test_get_tool(mock_db, monkeypatch):
    """GET /v1/admin/tools/{id} returns a single tool."""
    from app.api.routes.tools import get_tool

    tool = _make_tool_row()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = tool
    mock_db.execute = AsyncMock(return_value=mock_result)

    monkeypatch.setattr("app.api.routes.tools.is_admin_key", lambda _: True)

    result = await get_tool(tool_id="tool-1", db=mock_db, api_key="test-api-key")
    assert result.name == "test_tool"


@pytest.mark.asyncio
async def test_get_tool_not_found(mock_db, monkeypatch):
    """GET /v1/admin/tools/{id} returns 404 for missing tool."""
    from fastapi import HTTPException

    from app.api.routes.tools import get_tool

    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None
    mock_db.execute = AsyncMock(return_value=mock_result)

    monkeypatch.setattr("app.api.routes.tools.is_admin_key", lambda _: True)

    with pytest.raises(HTTPException) as exc_info:
        await get_tool(tool_id="nonexistent", db=mock_db, api_key="test-api-key")
    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_create_tool(mock_db, monkeypatch):
    """POST /v1/admin/tools creates a new tool."""
    from app.api.routes.tools import create_tool
    from app.schemas.tool import CreateToolRequest

    # No existing tool with that name
    mock_result_empty = MagicMock()
    mock_result_empty.scalar_one_or_none.return_value = None
    mock_db.execute = AsyncMock(return_value=mock_result_empty)

    # refresh populates timestamps
    async def mock_refresh(obj: object) -> None:
        obj.id = "tool-new"  # type: ignore[attr-defined]

    mock_db.refresh = mock_refresh

    monkeypatch.setattr("app.api.routes.tools.is_admin_key", lambda _: True)
    monkeypatch.setattr("app.api.routes.tools.invalidate_tool_cache", AsyncMock())

    body = CreateToolRequest(
        name="new_tool",
        display_name="New Tool",
        description="Does something.",
        parameters_schema={"type": "object", "properties": {}},
        tool_type="memory",
    )

    result = await create_tool(body=body, db=mock_db, api_key="test-api-key")
    assert result.name == "new_tool"
    mock_db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_tool_duplicate(mock_db, monkeypatch):
    """POST /v1/admin/tools returns 409 for duplicate name."""
    from fastapi import HTTPException

    from app.api.routes.tools import create_tool
    from app.schemas.tool import CreateToolRequest

    # Existing tool with same name
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = _make_tool_row()
    mock_db.execute = AsyncMock(return_value=mock_result)

    monkeypatch.setattr("app.api.routes.tools.is_admin_key", lambda _: True)

    body = CreateToolRequest(
        name="test_tool",
        display_name="Duplicate",
        description="Dup.",
        parameters_schema={"type": "object", "properties": {}},
        tool_type="memory",
    )

    with pytest.raises(HTTPException) as exc_info:
        await create_tool(body=body, db=mock_db, api_key="test-api-key")
    assert exc_info.value.status_code == 409


@pytest.mark.asyncio
async def test_update_tool(mock_db, monkeypatch):
    """PUT /v1/admin/tools/{id} updates the tool."""
    from app.api.routes.tools import update_tool
    from app.schemas.tool import UpdateToolRequest

    tool = _make_tool_row()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = tool
    mock_db.execute = AsyncMock(return_value=mock_result)
    mock_db.refresh = AsyncMock()

    monkeypatch.setattr("app.api.routes.tools.is_admin_key", lambda _: True)
    monkeypatch.setattr("app.api.routes.tools.invalidate_tool_cache", AsyncMock())

    body = UpdateToolRequest(description="Updated description")

    result = await update_tool(tool_id="tool-1", body=body, db=mock_db, api_key="test-api-key")
    assert result.description == "Updated description"
    mock_db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_delete_tool(mock_db, monkeypatch):
    """DELETE /v1/admin/tools/{id} deletes the tool."""
    from app.api.routes.tools import delete_tool

    tool = _make_tool_row()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = tool
    mock_db.execute = AsyncMock(return_value=mock_result)

    monkeypatch.setattr("app.api.routes.tools.is_admin_key", lambda _: True)
    monkeypatch.setattr("app.api.routes.tools.invalidate_tool_cache", AsyncMock())

    await delete_tool(tool_id="tool-1", db=mock_db, api_key="test-api-key")
    mock_db.delete.assert_awaited_once_with(tool)
    mock_db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_non_admin_rejected(mock_db, monkeypatch):
    """Non-admin API key gets 403."""
    from fastapi import HTTPException

    from app.api.routes.tools import list_tools

    monkeypatch.setattr("app.api.routes.tools.is_admin_key", lambda _: False)

    with pytest.raises(HTTPException) as exc_info:
        await list_tools(db=mock_db, api_key="user-key", is_active=None)
    assert exc_info.value.status_code == 403
