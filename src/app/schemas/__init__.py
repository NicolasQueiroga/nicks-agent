"""API schemas — re-exported for backward-compatible imports.

Usage:
    from app.schemas import UserResponse, RunResponse, MessageResponse
"""

from app.schemas.admin import (
    DeadLetterAckResponse,
    DeadLetterClearResponse,
    DeadLetterListResponse,
    ReembedStatusResponse,
    ReembedTriggerResponse,
)
from app.schemas.agent_task import (
    AgentTaskListResponse,
    AgentTaskResponse,
)
from app.schemas.common import (
    BaseSchema,
    ErrorResponse,
    HealthResponse,
    LLMHealthResponse,
    SSEEvent,
)
from app.schemas.core_memory import (
    CoreMemoryEntry,
    CoreMemoryListResponse,
    DeleteCoreMemoryResponse,
    UpsertCoreMemoryRequest,
)
from app.schemas.memory_block import (
    MemoryBlockListResponse,
    MemoryBlockResponse,
)
from app.schemas.message import (
    CreateMessageRequest,
    CreateMessageResponse,
    MessageResponse,
)
from app.schemas.run import (
    RunCancelResponse,
    RunDetailResponse,
    RunEventResponse,
    RunResponse,
    RunRetryResponse,
    RunStatsResponse,
)
from app.schemas.skill import (
    CreateSkillRequest,
    SkillResponse,
    UpdateSkillRequest,
)
from app.schemas.thread import (
    CreateThreadRequest,
    ThreadResponse,
)
from app.schemas.tool import (
    CreateToolRequest,
    ToolResponse,
    UpdateToolRequest,
)
from app.schemas.user import (
    CreateUserRequest,
    RegenerateKeyResponse,
    UserResponse,
    UserWithKeyResponse,
)

# Rebuild models with forward refs now that all types are available
RunDetailResponse.model_rebuild()
CreateMessageResponse.model_rebuild()
RunRetryResponse.model_rebuild()

__all__ = [
    "AgentTaskListResponse",
    "AgentTaskResponse",
    "BaseSchema",
    "CoreMemoryEntry",
    "CoreMemoryListResponse",
    "CreateMessageRequest",
    "CreateMessageResponse",
    "CreateThreadRequest",
    "CreateUserRequest",
    "DeadLetterAckResponse",
    "DeadLetterClearResponse",
    "DeadLetterListResponse",
    "DeleteCoreMemoryResponse",
    "ReembedStatusResponse",
    "ReembedTriggerResponse",
    "ErrorResponse",
    "HealthResponse",
    "LLMHealthResponse",
    "MemoryBlockListResponse",
    "MemoryBlockResponse",
    "MessageResponse",
    "RegenerateKeyResponse",
    "RunCancelResponse",
    "RunDetailResponse",
    "RunEventResponse",
    "RunResponse",
    "RunRetryResponse",
    "RunStatsResponse",
    "SkillResponse",
    "CreateSkillRequest",
    "UpdateSkillRequest",
    "SSEEvent",
    "ThreadResponse",
    "ToolResponse",
    "CreateToolRequest",
    "UpdateToolRequest",
    "UpsertCoreMemoryRequest",
    "UserResponse",
    "UserWithKeyResponse",
]
