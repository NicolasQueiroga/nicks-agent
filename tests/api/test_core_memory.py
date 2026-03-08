"""Tests for core memory API endpoints."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.core.config import settings


class MockCoreMemory:
    """Mock UserCoreMemory model."""

    def __init__(self, user_id: str, key: str, value: str):
        self.id = "cm-123"
        self.user_id = user_id
        self.key = key
        self.value = value
        self.created_at = datetime.now(UTC)
        self.updated_at = datetime.now(UTC)


@pytest.mark.asyncio
async def test_list_core_memory_admin(monkeypatch):
    """Admin can list a user's core memory."""
    from app.api.routes import core_memory as cm_routes

    entries = [
        {"key": "name", "value": "Nicolas", "updated_at": "2026-03-08T00:00:00"},
        {"key": "timezone", "value": "UTC-3", "updated_at": "2026-03-08T00:00:00"},
    ]

    monkeypatch.setattr(cm_routes, "get_core_memory", AsyncMock(return_value=entries))
    monkeypatch.setattr(cm_routes, "_resolve_user_id", AsyncMock(return_value="user-123"))

    result = await cm_routes.list_user_core_memory(
        user_id="user-123",
        api_key=settings.api_key,
        db=AsyncMock(),
    )

    assert result["count"] == 2
    assert len(result["entries"]) == 2


@pytest.mark.asyncio
async def test_upsert_core_memory_admin(monkeypatch):
    """Admin can upsert a core memory entry."""
    from app.api.routes import core_memory as cm_routes
    from app.schemas import UpsertCoreMemoryRequest

    mock_entry = MockCoreMemory("user-123", "name", "Nicolas")
    monkeypatch.setattr(cm_routes, "upsert_core_memory", AsyncMock(return_value=mock_entry))
    monkeypatch.setattr(cm_routes, "_resolve_user_id", AsyncMock(return_value="user-123"))

    request = UpsertCoreMemoryRequest(key="name", value="Nicolas")
    result = await cm_routes.upsert_user_core_memory(
        user_id="user-123",
        request=request,
        api_key=settings.api_key,
        db=AsyncMock(),
    )

    assert result["key"] == "name"
    assert result["value"] == "Nicolas"


@pytest.mark.asyncio
async def test_delete_core_memory_admin(monkeypatch):
    """Admin can delete a core memory entry."""
    from app.api.routes import core_memory as cm_routes

    monkeypatch.setattr(cm_routes, "delete_core_memory", AsyncMock(return_value=True))
    monkeypatch.setattr(cm_routes, "_resolve_user_id", AsyncMock(return_value="user-123"))

    result = await cm_routes.delete_user_core_memory(
        user_id="user-123",
        key="name",
        api_key=settings.api_key,
        db=AsyncMock(),
    )

    assert result["key"] == "name"
    assert result["deleted"] is True


@pytest.mark.asyncio
async def test_delete_core_memory_not_found(monkeypatch):
    """Delete should raise 404 when entry doesn't exist."""
    from fastapi import HTTPException

    from app.api.routes import core_memory as cm_routes

    monkeypatch.setattr(cm_routes, "delete_core_memory", AsyncMock(return_value=False))
    monkeypatch.setattr(cm_routes, "_resolve_user_id", AsyncMock(return_value="user-123"))

    with pytest.raises(HTTPException) as exc_info:
        await cm_routes.delete_user_core_memory(
            user_id="user-123",
            key="nonexistent",
            api_key=settings.api_key,
            db=AsyncMock(),
        )

    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_list_my_core_memory(monkeypatch):
    """User can list their own core memory."""
    from app.api.routes import core_memory as cm_routes

    entries = [{"key": "name", "value": "Nick", "updated_at": "2026-03-08T00:00:00"}]
    monkeypatch.setattr(cm_routes, "get_core_memory", AsyncMock(return_value=entries))

    user = MagicMock()
    user.id = "user-456"

    result = await cm_routes.list_my_core_memory(user=user, db=AsyncMock())

    assert result["count"] == 1
    assert result["entries"][0].key == "name"


@pytest.mark.asyncio
async def test_upsert_my_core_memory(monkeypatch):
    """User can upsert their own core memory."""
    from app.api.routes import core_memory as cm_routes
    from app.schemas import UpsertCoreMemoryRequest

    mock_entry = MockCoreMemory("user-456", "language", "Portuguese")
    monkeypatch.setattr(cm_routes, "upsert_core_memory", AsyncMock(return_value=mock_entry))

    user = MagicMock()
    user.id = "user-456"

    request = UpsertCoreMemoryRequest(key="language", value="Portuguese")
    result = await cm_routes.upsert_my_core_memory(request=request, user=user, db=AsyncMock())

    assert result["key"] == "language"
    assert result["value"] == "Portuguese"


@pytest.mark.asyncio
async def test_upsert_core_memory_limit_exceeded(monkeypatch):
    """Should return 409 when user exceeds entry limit."""
    from fastapi import HTTPException

    from app.api.routes import core_memory as cm_routes
    from app.services.memory.core import CoreMemoryLimitError

    monkeypatch.setattr(
        cm_routes,
        "upsert_core_memory",
        AsyncMock(side_effect=CoreMemoryLimitError("limit reached")),
    )
    monkeypatch.setattr(cm_routes, "_resolve_user_id", AsyncMock(return_value="user-123"))

    from app.schemas import UpsertCoreMemoryRequest

    request = UpsertCoreMemoryRequest(key="too_many", value="x")
    with pytest.raises(HTTPException) as exc_info:
        await cm_routes.upsert_user_core_memory(
            user_id="user-123",
            request=request,
            api_key=settings.api_key,
            db=AsyncMock(),
        )

    assert exc_info.value.status_code == 409
