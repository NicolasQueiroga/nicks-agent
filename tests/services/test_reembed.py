"""Tests for the re-embedding admin endpoints and task."""

import pytest


@pytest.mark.asyncio
async def test_reembed_status_schema():
    """Test ReembedStatusResponse schema has correct fields."""
    from app.schemas.admin import ReembedStatusResponse

    response = ReembedStatusResponse(
        embedding_model="nomic-embed-text",
        embedding_dimension=768,
        total_items=100,
        current_model_items=80,
        stale_items=15,
        unembedded_items=5,
    )

    assert response.embedding_model == "nomic-embed-text"
    assert response.embedding_dimension == 768
    assert response.total_items == 100
    assert response.current_model_items == 80
    assert response.stale_items == 15
    assert response.unembedded_items == 5


@pytest.mark.asyncio
async def test_reembed_trigger_schema():
    """Test ReembedTriggerResponse schema."""
    from app.schemas.admin import ReembedTriggerResponse

    # With task ID (Celery mode)
    response = ReembedTriggerResponse(
        task_id="celery-task-123",
        message="Re-embedding job queued",
    )
    assert response.task_id == "celery-task-123"

    # Without task ID (sync mode)
    response = ReembedTriggerResponse(
        task_id=None,
        message="Re-embedding completed",
    )
    assert response.task_id is None


@pytest.mark.asyncio
async def test_memory_item_model_has_embedding_fields():
    """Test MemoryItem model has all embedding pipeline fields."""
    from app.db.models.memory import MemoryItem

    # Check that all expected columns exist on the model
    mapper = MemoryItem.__table__

    column_names = {col.name for col in mapper.columns}

    assert "user_id" in column_names
    assert "source_message_id" in column_names
    assert "embedding_model" in column_names
    assert "content_hash" in column_names
    assert "embedding" in column_names
    assert "thread_id" in column_names
    assert "type" in column_names
    assert "text" in column_names


@pytest.mark.asyncio
async def test_memory_item_embedding_dimension():
    """Test MemoryItem embedding column has correct dimension (768)."""
    from app.db.models.memory import MemoryItem

    embedding_col = MemoryItem.__table__.columns["embedding"]
    # pgvector Vector type stores dimension
    assert embedding_col.type.dim == 768


@pytest.mark.asyncio
async def test_memory_item_has_hnsw_index():
    """Test MemoryItem table has HNSW index defined."""
    from app.db.models.memory import MemoryItem

    index_names = {idx.name for idx in MemoryItem.__table__.indexes}
    assert "ix_memory_items_embedding_hnsw" in index_names


@pytest.mark.asyncio
async def test_memory_item_has_content_hash_index():
    """Test MemoryItem table has content_hash index."""
    from app.db.models.memory import MemoryItem

    index_names = {idx.name for idx in MemoryItem.__table__.indexes}
    assert "ix_memory_items_content_hash" in index_names


@pytest.mark.asyncio
async def test_memory_item_has_user_id_index():
    """Test MemoryItem table has user_id index."""
    from app.db.models.memory import MemoryItem

    index_names = {idx.name for idx in MemoryItem.__table__.indexes}
    assert "ix_memory_items_user_id" in index_names
