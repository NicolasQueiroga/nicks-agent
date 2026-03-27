"""Admin skill CRUD API — manage the agent's skill registry."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import ApiKey, DbSession
from app.core.logging import get_logger
from app.core.security import is_admin_key
from app.db.models.skill import Skill
from app.schemas.skill import CreateSkillRequest, SkillResponse, UpdateSkillRequest
from app.services.tools.skills import invalidate_skill_cache

logger = get_logger(__name__)

router = APIRouter()


def _require_admin(api_key: str) -> None:
    """Raise 403 if caller is not using the admin key."""
    if not is_admin_key(api_key):
        raise HTTPException(status_code=403, detail="Admin access required.")


# ---------------------------------------------------------------------------
# List skills
# ---------------------------------------------------------------------------


@router.get(
    "",
    response_model=list[SkillResponse],
    summary="List all skills",
)
async def list_skills(
    db: DbSession,
    api_key: ApiKey,
    is_active: bool | None = None,
    category: str | None = None,
) -> list[Skill]:
    """List all registered skills, optionally filtered by active state or category."""
    _require_admin(api_key)

    query = select(Skill).order_by(Skill.category.nulls_last(), Skill.name)
    if is_active is not None:
        query = query.where(Skill.is_active.is_(is_active))
    if category is not None:
        query = query.where(Skill.category == category)

    result = await db.execute(query)
    return list(result.scalars().all())


# ---------------------------------------------------------------------------
# Get skill by ID
# ---------------------------------------------------------------------------


@router.get(
    "/{skill_id}",
    response_model=SkillResponse,
    summary="Get skill by ID",
)
async def get_skill(
    skill_id: str,
    db: DbSession,
    api_key: ApiKey,
) -> Skill:
    """Get a single skill by its ID."""
    _require_admin(api_key)

    result = await db.execute(select(Skill).where(Skill.id == skill_id))
    skill = result.scalar_one_or_none()
    if skill is None:
        raise HTTPException(status_code=404, detail="Skill not found.")
    return skill


# ---------------------------------------------------------------------------
# Create skill
# ---------------------------------------------------------------------------


@router.post(
    "",
    response_model=SkillResponse,
    status_code=201,
    summary="Create a new skill",
)
async def create_skill(
    body: CreateSkillRequest,
    db: DbSession,
    api_key: ApiKey,
) -> Skill:
    """Create a new skill definition."""
    _require_admin(api_key)

    # Check for duplicate name
    existing = await db.execute(select(Skill).where(Skill.name == body.name))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Skill with name '{body.name}' already exists.",
        )

    skill = Skill(
        name=body.name,
        display_name=body.display_name,
        description=body.description,
        prompt=body.prompt,
        category=body.category,
        tools_required=body.tools_required,
        is_active=body.is_active,
    )
    db.add(skill)
    await db.commit()
    await db.refresh(skill)

    await invalidate_skill_cache()
    logger.info("skill_created", skill_id=skill.id, name=skill.name)
    return skill


# ---------------------------------------------------------------------------
# Update skill
# ---------------------------------------------------------------------------


@router.put(
    "/{skill_id}",
    response_model=SkillResponse,
    summary="Update a skill",
)
async def update_skill(
    skill_id: str,
    body: UpdateSkillRequest,
    db: DbSession,
    api_key: ApiKey,
) -> Skill:
    """Update an existing skill.  Only provided fields are changed."""
    _require_admin(api_key)

    result = await db.execute(select(Skill).where(Skill.id == skill_id))
    skill = result.scalar_one_or_none()
    if skill is None:
        raise HTTPException(status_code=404, detail="Skill not found.")

    update_data = body.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(skill, field, value)

    await db.commit()
    await db.refresh(skill)

    await invalidate_skill_cache(skill.name)
    logger.info("skill_updated", skill_id=skill.id, fields=list(update_data.keys()))
    return skill


# ---------------------------------------------------------------------------
# Delete skill
# ---------------------------------------------------------------------------


@router.delete(
    "/{skill_id}",
    status_code=204,
    summary="Delete a skill",
)
async def delete_skill(
    skill_id: str,
    db: DbSession,
    api_key: ApiKey,
) -> None:
    """Hard-delete a skill.  System-seeded skills cannot be deleted."""
    _require_admin(api_key)

    result = await db.execute(select(Skill).where(Skill.id == skill_id))
    skill = result.scalar_one_or_none()
    if skill is None:
        raise HTTPException(status_code=404, detail="Skill not found.")

    if skill.is_system:
        raise HTTPException(
            status_code=403,
            detail=f"Cannot delete system skill '{skill.name}'.",
        )

    await db.delete(skill)
    await db.commit()

    await invalidate_skill_cache(skill.name)
    logger.info("skill_deleted", skill_id=skill_id, name=skill.name)
