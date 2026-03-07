"""Admin schemas."""

from typing import Any

from pydantic import Field

from app.schemas.common import BaseSchema


class DeadLetterEntry(BaseSchema):
    """Single dead-letter entry."""

    run_id: str | None = None
    task_id: str | None = None
    error: str | None = None
    retries: int | None = None
    ts: str | None = None


class DeadLetterListResponse(BaseSchema):
    """Response listing dead-letter entries."""

    dead_letters: list[dict[str, Any]] = Field(default_factory=list)
    count: int = 0


class DeadLetterAckResponse(BaseSchema):
    """Response after acknowledging a dead letter."""

    run_id: str
    removed: int


class DeadLetterClearResponse(BaseSchema):
    """Response after clearing all dead letters."""

    cleared: int


class ReembedTriggerResponse(BaseSchema):
    """Response after triggering a re-embed job."""

    task_id: str | None = None
    message: str


class ReembedStatusResponse(BaseSchema):
    """Status of the embedding pipeline."""

    embedding_model: str
    embedding_dimension: int
    total_items: int
    current_model_items: int
    stale_items: int
    unembedded_items: int
