"""Tests for memory block service — CRUD, cache, formatting."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.memory.blocks import (
    BlockCharLimitError,
    BlockNotFoundError,
    BlockReadOnlyError,
    BlockTextNotFoundError,
    append_to_block,
    format_blocks_for_prompt,
    remove_from_block,
    replace_in_block,
)


class TestFormatBlocksForPrompt:
    """Tests for XML prompt rendering."""

    def test_empty_blocks(self):
        assert format_blocks_for_prompt([]) == ""

    def test_single_block(self):
        blocks = [
            {
                "label": "human",
                "description": "About the user.",
                "value": "Name: Nicolas",
                "is_read_only": False,
            }
        ]
        result = format_blocks_for_prompt(blocks)
        assert "<memory_blocks>" in result
        assert '<block label="human">' in result
        assert "<description>About the user.</description>" in result
        assert "Name: Nicolas" in result
        assert "</memory_blocks>" in result

    def test_read_only_block(self):
        blocks = [
            {
                "label": "persona",
                "description": "Agent identity.",
                "value": "I am helpful.",
                "is_read_only": True,
            }
        ]
        result = format_blocks_for_prompt(blocks)
        assert 'read_only="true"' in result


class TestAppendToBlock:
    """Tests for appending content to a block."""

    @pytest.mark.asyncio
    async def test_append_success(self, mock_db):
        block = MagicMock()
        block.value = "Name: Nicolas"
        block.char_limit = 100000
        block.is_read_only = False

        with (
            patch(
                "app.services.memory.blocks._get_block", new_callable=AsyncMock, return_value=block
            ),
            patch("app.services.memory.blocks._invalidate_cache", new_callable=AsyncMock),
        ):
            result = await append_to_block("user-1", "human", "Likes Python", mock_db)

        assert result["status"] == "ok"
        assert block.value == "Name: Nicolas\nLikes Python"

    @pytest.mark.asyncio
    async def test_append_to_empty_block(self, mock_db):
        block = MagicMock()
        block.value = ""
        block.char_limit = 100000
        block.is_read_only = False

        with (
            patch(
                "app.services.memory.blocks._get_block", new_callable=AsyncMock, return_value=block
            ),
            patch("app.services.memory.blocks._invalidate_cache", new_callable=AsyncMock),
        ):
            result = await append_to_block("user-1", "human", "First fact", mock_db)

        assert result["status"] == "ok"
        assert block.value == "First fact"

    @pytest.mark.asyncio
    async def test_append_exceeds_char_limit(self, mock_db):
        block = MagicMock()
        block.value = "x" * 95
        block.char_limit = 100
        block.is_read_only = False

        with (
            patch(
                "app.services.memory.blocks._get_block", new_callable=AsyncMock, return_value=block
            ),
            pytest.raises(BlockCharLimitError),
        ):
            await append_to_block("user-1", "human", "y" * 10, mock_db)


class TestReplaceInBlock:
    """Tests for find-and-replace in a block."""

    @pytest.mark.asyncio
    async def test_replace_success(self, mock_db):
        block = MagicMock()
        block.value = "Name: Nick"
        block.char_limit = 100000
        block.is_read_only = False

        with (
            patch(
                "app.services.memory.blocks._get_block", new_callable=AsyncMock, return_value=block
            ),
            patch("app.services.memory.blocks._invalidate_cache", new_callable=AsyncMock),
        ):
            result = await replace_in_block("user-1", "human", "Nick", "Nicolas", mock_db)

        assert result["status"] == "ok"
        assert block.value == "Name: Nicolas"

    @pytest.mark.asyncio
    async def test_replace_text_not_found(self, mock_db):
        block = MagicMock()
        block.value = "Name: Nicolas"
        block.is_read_only = False

        with (
            patch(
                "app.services.memory.blocks._get_block", new_callable=AsyncMock, return_value=block
            ),
            pytest.raises(BlockTextNotFoundError),
        ):
            await replace_in_block("user-1", "human", "Nonexistent", "New", mock_db)


class TestRemoveFromBlock:
    """Tests for removing content from a block."""

    @pytest.mark.asyncio
    async def test_remove_success(self, mock_db):
        block = MagicMock()
        block.value = "Name: Nicolas\nLikes Python"
        block.is_read_only = False

        with (
            patch(
                "app.services.memory.blocks._get_block", new_callable=AsyncMock, return_value=block
            ),
            patch("app.services.memory.blocks._invalidate_cache", new_callable=AsyncMock),
        ):
            result = await remove_from_block("user-1", "human", "Likes Python", mock_db)

        assert result["status"] == "ok"
        assert "Likes Python" not in block.value

    @pytest.mark.asyncio
    async def test_remove_text_not_found(self, mock_db):
        block = MagicMock()
        block.value = "Name: Nicolas"
        block.is_read_only = False

        with (
            patch(
                "app.services.memory.blocks._get_block", new_callable=AsyncMock, return_value=block
            ),
            pytest.raises(BlockTextNotFoundError),
        ):
            await remove_from_block("user-1", "human", "Nonexistent", mock_db)


class TestBlockValidation:
    """Tests for read-only and not-found validation."""

    @pytest.mark.asyncio
    async def test_read_only_block_raises(self, mock_db):
        with (
            patch(
                "app.services.memory.blocks._get_block",
                new_callable=AsyncMock,
                side_effect=BlockReadOnlyError("read-only"),
            ),
            pytest.raises(BlockReadOnlyError),
        ):
            await append_to_block("user-1", "persona", "New content", mock_db)

    @pytest.mark.asyncio
    async def test_not_found_block_raises(self, mock_db):
        with (
            patch(
                "app.services.memory.blocks._get_block",
                new_callable=AsyncMock,
                side_effect=BlockNotFoundError("not found"),
            ),
            pytest.raises(BlockNotFoundError),
        ):
            await append_to_block("user-1", "nonexistent", "Content", mock_db)
