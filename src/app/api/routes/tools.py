"""Admin tool CRUD API — manage the agent's tool registry."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import ApiKey, DbSession
from app.core.logging import get_logger
from app.core.security import is_admin_key
from app.db.models.tool import Tool
from app.schemas.tool import CreateToolRequest, ToolResponse, UpdateToolRequest
from app.services.tools.registry import invalidate_tool_cache

logger = get_logger(__name__)

router = APIRouter()


def _require_admin(api_key: str) -> None:
    """Raise 403 if caller is not using the admin key."""
    if not is_admin_key(api_key):
        raise HTTPException(status_code=403, detail="Admin access required.")


# ---------------------------------------------------------------------------
# List tools
# ---------------------------------------------------------------------------


@router.get(
    "",
    response_model=list[ToolResponse],
    summary="List all tools",
)
async def list_tools(
    db: DbSession,
    api_key: ApiKey,
    is_active: bool | None = None,
) -> list[Tool]:
    """List all registered tools, optionally filtered by active state."""
    _require_admin(api_key)

    query = select(Tool).order_by(Tool.name)
    if is_active is not None:
        query = query.where(Tool.is_active.is_(is_active))

    result = await db.execute(query)
    return list(result.scalars().all())


# ---------------------------------------------------------------------------
# Get tool by ID
# ---------------------------------------------------------------------------


@router.get(
    "/{tool_id}",
    response_model=ToolResponse,
    summary="Get tool by ID",
)
async def get_tool(
    tool_id: str,
    db: DbSession,
    api_key: ApiKey,
) -> Tool:
    """Get a single tool by its ID."""
    _require_admin(api_key)

    result = await db.execute(select(Tool).where(Tool.id == tool_id))
    tool = result.scalar_one_or_none()
    if tool is None:
        raise HTTPException(status_code=404, detail="Tool not found.")
    return tool


# ---------------------------------------------------------------------------
# Create tool
# ---------------------------------------------------------------------------


@router.post(
    "",
    response_model=ToolResponse,
    status_code=201,
    summary="Create a new tool",
)
async def create_tool(
    body: CreateToolRequest,
    db: DbSession,
    api_key: ApiKey,
) -> Tool:
    """Create a new tool definition."""
    _require_admin(api_key)

    # Check for duplicate name
    existing = await db.execute(select(Tool).where(Tool.name == body.name))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Tool with name '{body.name}' already exists.",
        )

    tool = Tool(
        name=body.name,
        display_name=body.display_name,
        description=body.description,
        parameters_schema=body.parameters_schema,
        tool_type=body.tool_type,
        is_active=body.is_active,
    )
    db.add(tool)
    await db.commit()
    await db.refresh(tool)

    await invalidate_tool_cache()
    logger.info("tool_created", tool_id=tool.id, name=tool.name)
    return tool


# ---------------------------------------------------------------------------
# Update tool
# ---------------------------------------------------------------------------


@router.put(
    "/{tool_id}",
    response_model=ToolResponse,
    summary="Update a tool",
)
async def update_tool(
    tool_id: str,
    body: UpdateToolRequest,
    db: DbSession,
    api_key: ApiKey,
) -> Tool:
    """Update an existing tool.  Only provided fields are changed."""
    _require_admin(api_key)

    result = await db.execute(select(Tool).where(Tool.id == tool_id))
    tool = result.scalar_one_or_none()
    if tool is None:
        raise HTTPException(status_code=404, detail="Tool not found.")

    update_data = body.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(tool, field, value)

    await db.commit()
    await db.refresh(tool)

    await invalidate_tool_cache()
    logger.info("tool_updated", tool_id=tool.id, fields=list(update_data.keys()))
    return tool


# ---------------------------------------------------------------------------
# Delete tool
# ---------------------------------------------------------------------------


@router.delete(
    "/{tool_id}",
    status_code=204,
    summary="Delete a tool",
)
async def delete_tool(
    tool_id: str,
    db: DbSession,
    api_key: ApiKey,
) -> None:
    """Hard-delete a tool from the registry."""
    _require_admin(api_key)

    result = await db.execute(select(Tool).where(Tool.id == tool_id))
    tool = result.scalar_one_or_none()
    if tool is None:
        raise HTTPException(status_code=404, detail="Tool not found.")

    await db.delete(tool)
    await db.commit()

    await invalidate_tool_cache()
    logger.info("tool_deleted", tool_id=tool_id, name=tool.name)
