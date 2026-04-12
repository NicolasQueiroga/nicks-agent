"""AgentTask schemas — request/response models for subagent tasks."""

from datetime import datetime

from pydantic import Field

from app.schemas.common import BaseSchema


class AgentTaskResponse(BaseSchema):
    """Agent task detail returned by the API."""

    id: str
    parent_run_id: str
    user_id: str
    skill_name: str
    status: str
    prompt: str
    result: str | None
    error: str | None
    metadata_: dict | None = Field(default=None, alias="metadata_")
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class AgentTaskListResponse(BaseSchema):
    """List of agent tasks."""

    tasks: list[AgentTaskResponse]
    total: int
