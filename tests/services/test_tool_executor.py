"""Tests for tool executor — dispatch, memory, retrieval, archival handlers."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.json import json_dumps

TOOL_TYPE_MAP = {
    "core_memory_append": "memory",
    "core_memory_replace": "memory",
    "core_memory_remove": "memory",
    "recall_memory_search": "retrieval",
    "archival_memory_insert": "archival",
    "read_skill": "skill",
}


@pytest.mark.asyncio
async def test_unknown_tool_returns_error(mock_db):
    """Unknown tool name returns an error result."""
    from app.services.tools.executor import execute_tool

    result = await execute_tool("nonexistent_tool", '{"x": 1}', "user-1", mock_db, TOOL_TYPE_MAP)
    assert result["status"] == "error"
    assert "Unknown tool" in result["message"]


@pytest.mark.asyncio
async def test_invalid_json_returns_error(mock_db):
    """Invalid JSON arguments return a parse error."""
    from app.services.tools.executor import execute_tool

    result = await execute_tool(
        "core_memory_append", "not-json{{{", "user-1", mock_db, TOOL_TYPE_MAP
    )
    assert result["status"] == "error"
    assert "Invalid JSON" in result["message"]


@pytest.mark.asyncio
async def test_memory_append_dispatches(mock_db):
    """core_memory_append routes to block service append."""
    from app.services.tools.executor import execute_tool

    with patch(
        "app.services.memory.blocks.append_to_block",
        new_callable=AsyncMock,
        return_value={
            "status": "ok",
            "message": "Appended to 'human' block. New length: 50 chars.",
        },
    ):
        result = await execute_tool(
            "core_memory_append",
            json_dumps({"label": "human", "content": "Name: Nicolas"}),
            "user-1",
            mock_db,
            TOOL_TYPE_MAP,
        )

    assert result["status"] == "ok"
    assert "Appended" in result["message"]


@pytest.mark.asyncio
async def test_memory_replace_dispatches(mock_db):
    """core_memory_replace routes to block service replace."""
    from app.services.tools.executor import execute_tool

    with patch(
        "app.services.memory.blocks.replace_in_block",
        new_callable=AsyncMock,
        return_value={"status": "ok", "message": "Replaced text in 'human' block."},
    ):
        result = await execute_tool(
            "core_memory_replace",
            json_dumps({"label": "human", "old_text": "Name: Nick", "new_text": "Name: Nicolas"}),
            "user-1",
            mock_db,
            TOOL_TYPE_MAP,
        )

    assert result["status"] == "ok"
    assert "Replaced" in result["message"]


@pytest.mark.asyncio
async def test_memory_remove_dispatches(mock_db):
    """core_memory_remove routes to block service remove."""
    from app.services.tools.executor import execute_tool

    with patch(
        "app.services.memory.blocks.remove_from_block",
        new_callable=AsyncMock,
        return_value={"status": "ok", "message": "Removed text from 'human' block."},
    ):
        result = await execute_tool(
            "core_memory_remove",
            json_dumps({"label": "human", "content": "Old fact"}),
            "user-1",
            mock_db,
            TOOL_TYPE_MAP,
        )

    assert result["status"] == "ok"
    assert "Removed" in result["message"]


@pytest.mark.asyncio
async def test_memory_append_missing_label(mock_db):
    """core_memory_append with missing label returns error."""
    from app.services.tools.executor import execute_tool

    result = await execute_tool(
        "core_memory_append",
        json_dumps({"content": "Nicolas"}),
        "user-1",
        mock_db,
        TOOL_TYPE_MAP,
    )
    assert result["status"] == "error"
    assert "required" in result["message"]


@pytest.mark.asyncio
async def test_recall_search_returns_results(mock_db):
    """recall_memory_search returns formatted results from retrieval."""
    from app.services.tools.executor import execute_tool

    mock_memories = [
        {"text": "User likes Python", "type": "message", "score": 0.12, "created_at": None},
    ]

    with patch(
        "app.services.memory.retrieval.recall_memories",
        new_callable=AsyncMock,
        return_value=mock_memories,
    ):
        result = await execute_tool(
            "recall_memory_search",
            json_dumps({"query": "programming language"}),
            "user-1",
            mock_db,
            TOOL_TYPE_MAP,
        )

    assert result["status"] == "ok"
    assert len(result["results"]) == 1
    assert result["results"][0]["text"] == "User likes Python"


@pytest.mark.asyncio
async def test_recall_search_empty(mock_db):
    """recall_memory_search with no results returns empty list."""
    from app.services.tools.executor import execute_tool

    with patch(
        "app.services.memory.retrieval.recall_memories",
        new_callable=AsyncMock,
        return_value=[],
    ):
        result = await execute_tool(
            "recall_memory_search",
            json_dumps({"query": "nonexistent topic"}),
            "user-1",
            mock_db,
            TOOL_TYPE_MAP,
        )

    assert result["status"] == "ok"
    assert result["results"] == []


@pytest.mark.asyncio
async def test_recall_search_missing_query(mock_db):
    """recall_memory_search with missing query returns error."""
    from app.services.tools.executor import execute_tool

    result = await execute_tool(
        "recall_memory_search",
        json_dumps({}),
        "user-1",
        mock_db,
        TOOL_TYPE_MAP,
    )
    assert result["status"] == "error"
    assert "required" in result["message"]


@pytest.mark.asyncio
async def test_archival_insert_creates_item(mock_db):
    """archival_memory_insert creates a MemoryItem with type='archival'."""
    from app.services.tools.executor import execute_tool

    # Patch at the source module since executor uses a local import
    with patch("app.db.models.memory.MemoryItem") as MockItem:
        mock_instance = MagicMock()
        mock_instance.id = "item-123"
        MockItem.return_value = mock_instance

        result = await execute_tool(
            "archival_memory_insert",
            json_dumps({"content": "User prefers dark mode"}),
            "user-1",
            mock_db,
            TOOL_TYPE_MAP,
        )

    assert result["status"] == "ok"
    assert "item-123" in result["message"]
    assert result["_archival_item_id"] == "item-123"
    mock_db.add.assert_called_once_with(mock_instance)
    mock_db.flush.assert_awaited_once()


@pytest.mark.asyncio
async def test_archival_insert_missing_content(mock_db):
    """archival_memory_insert with missing content returns error."""
    from app.services.tools.executor import execute_tool

    result = await execute_tool(
        "archival_memory_insert",
        json_dumps({}),
        "user-1",
        mock_db,
        TOOL_TYPE_MAP,
    )
    assert result["status"] == "error"
    assert "required" in result["message"]


def test_format_tool_result_for_llm():
    """format_tool_result_for_llm produces correct OpenAI tool message."""
    from app.services.tools.executor import format_tool_result_for_llm

    result = format_tool_result_for_llm("call-1", {"status": "ok", "message": "done"})
    assert result["role"] == "tool"
    assert result["tool_call_id"] == "call-1"
    assert "ok" in result["content"]


@pytest.mark.asyncio
async def test_unsupported_tool_type(mock_db):
    """A tool with an unsupported type returns error."""
    from app.services.tools.executor import execute_tool

    custom_map = {"custom_tool": "custom_type"}
    result = await execute_tool("custom_tool", json_dumps({"x": 1}), "user-1", mock_db, custom_map)
    assert result["status"] == "error"
    assert "Unsupported tool type" in result["message"]


# ---------------------------------------------------------------------------
# read_skill with tools_required validation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_read_skill_all_tools_available(mock_db, monkeypatch):
    """read_skill returns prompt without warning when all required tools are active."""
    from app.services.tools import registry as registry_mod
    from app.services.tools import skills as skills_mod
    from app.services.tools.executor import execute_tool

    monkeypatch.setattr(
        skills_mod,
        "get_skill_prompt",
        AsyncMock(return_value="# Resumo\n\nInstruções."),
    )
    monkeypatch.setattr(
        skills_mod,
        "get_skill_tools_required",
        AsyncMock(return_value=["recall_memory_search", "archival_memory_insert"]),
    )
    monkeypatch.setattr(
        registry_mod,
        "get_tool_type_map",
        AsyncMock(
            return_value={
                "recall_memory_search": "retrieval",
                "archival_memory_insert": "archival",
            }
        ),
    )

    result = await execute_tool(
        "read_skill",
        json_dumps({"name": "resumo"}),
        "user-1",
        mock_db,
        TOOL_TYPE_MAP,
    )

    assert result["status"] == "ok"
    assert "prompt" in result
    assert "warning" not in result


@pytest.mark.asyncio
async def test_read_skill_missing_required_tool(mock_db, monkeypatch):
    """read_skill returns warning when a required tool is not in the active registry."""
    from app.services.tools import registry as registry_mod
    from app.services.tools import skills as skills_mod
    from app.services.tools.executor import execute_tool

    monkeypatch.setattr(
        skills_mod,
        "get_skill_prompt",
        AsyncMock(return_value="# Resumo\n\nInstruções."),
    )
    monkeypatch.setattr(
        skills_mod,
        "get_skill_tools_required",
        AsyncMock(return_value=["recall_memory_search", "web_search"]),
    )
    monkeypatch.setattr(
        registry_mod,
        "get_tool_type_map",
        AsyncMock(return_value={"recall_memory_search": "retrieval"}),  # web_search missing
    )

    result = await execute_tool(
        "read_skill",
        json_dumps({"name": "resumo"}),
        "user-1",
        mock_db,
        TOOL_TYPE_MAP,
    )

    assert result["status"] == "ok"
    assert "prompt" in result
    assert "warning" in result
    assert "web_search" in result["warning"]


@pytest.mark.asyncio
async def test_read_skill_no_required_tools(mock_db, monkeypatch):
    """read_skill with empty tools_required returns prompt without warning."""
    from app.services.tools import registry as registry_mod
    from app.services.tools import skills as skills_mod
    from app.services.tools.executor import execute_tool

    monkeypatch.setattr(
        skills_mod,
        "get_skill_prompt",
        AsyncMock(return_value="# Simple Skill\n\nNo tools needed."),
    )
    monkeypatch.setattr(
        skills_mod,
        "get_skill_tools_required",
        AsyncMock(return_value=[]),
    )
    monkeypatch.setattr(
        registry_mod,
        "get_tool_type_map",
        AsyncMock(return_value={}),
    )

    result = await execute_tool(
        "read_skill",
        json_dumps({"name": "simple"}),
        "user-1",
        mock_db,
        TOOL_TYPE_MAP,
    )

    assert result["status"] == "ok"
    assert "warning" not in result
