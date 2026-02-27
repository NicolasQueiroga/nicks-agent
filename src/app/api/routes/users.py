"""User management endpoints."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import ApiKey, CurrentUser, DbSession, RequiredUser
from app.core.logging import get_logger
from app.core.security import is_admin_key
from app.db.models import User
from app.schemas import (
    CreateUserRequest,
    RegenerateKeyResponse,
    UserResponse,
    UserWithKeyResponse,
)
from app.services.user_auth import (
    create_user,
    deactivate_user,
    get_user_by_email,
    get_user_by_phone,
    regenerate_api_key,
)

logger = get_logger(__name__)

router = APIRouter()


@router.post("", response_model=UserWithKeyResponse, status_code=201)
async def create_new_user(
    request: CreateUserRequest,
    db: DbSession,
    api_key: ApiKey,
) -> UserWithKeyResponse:
    """
    Create a new user account.

    Requires admin API key. Returns the user info along with their
    API key (only shown once - store it securely).

    At least one of phone_number or email must be provided.

    Args:
        request: User creation request
        db: Database session
        api_key: Admin API key

    Returns:
        The created user and their API key

    Raises:
        HTTPException: If not using admin key or identity already exists
    """
    # Only admin can create users
    if not is_admin_key(api_key):
        raise HTTPException(
            status_code=403,
            detail="Only admin can create users",
        )

    # Validate at least one identity
    if not request.phone_number and not request.email:
        raise HTTPException(
            status_code=422,
            detail="At least one of phone_number or email is required",
        )

    # Check for existing user with same identity
    if request.phone_number:
        existing = await get_user_by_phone(db, request.phone_number)
        if existing:
            raise HTTPException(
                status_code=409,
                detail="User with this phone number already exists",
            )

    if request.email:
        existing = await get_user_by_email(db, request.email)
        if existing:
            raise HTTPException(
                status_code=409,
                detail="User with this email already exists",
            )

    # Create user
    user, plain_api_key = await create_user(
        db,
        phone_number=request.phone_number,
        email=request.email,
        display_name=request.display_name,
        timezone=request.timezone,
        preferences=request.preferences,
    )
    await db.commit()
    await db.refresh(user)

    return UserWithKeyResponse(
        user=UserResponse(
            id=user.id,
            phone_number=user.phone_number,
            email=user.email,
            display_name=user.display_name,
            timezone=user.timezone,
            is_active=user.is_active,
            created_at=user.created_at,
            last_seen_at=user.last_seen_at,
        ),
        api_key=plain_api_key,
    )


@router.get("/me", response_model=UserResponse)
async def get_current_user_info(
    user: RequiredUser,
) -> UserResponse:
    """
    Get the current user's information.

    Requires a user API key (not admin key).

    Args:
        user: The authenticated user

    Returns:
        The user's information
    """
    return UserResponse(
        id=user.id,
        phone_number=user.phone_number,
        email=user.email,
        display_name=user.display_name,
        timezone=user.timezone,
        is_active=user.is_active,
        created_at=user.created_at,
        last_seen_at=user.last_seen_at,
    )


@router.post("/me/regenerate-key", response_model=RegenerateKeyResponse)
async def regenerate_user_api_key(
    user: RequiredUser,
    db: DbSession,
) -> RegenerateKeyResponse:
    """
    Regenerate the current user's API key.

    The old key is immediately invalidated. Store the new key securely.

    Args:
        user: The authenticated user
        db: Database session

    Returns:
        The new API key
    """
    new_key = await regenerate_api_key(db, user.id)
    await db.commit()

    return RegenerateKeyResponse(api_key=new_key)


@router.post("/{user_id}/regenerate-key", response_model=RegenerateKeyResponse)
async def admin_regenerate_user_key(
    user_id: str,
    db: DbSession,
    api_key: ApiKey,
) -> RegenerateKeyResponse:
    """
    Regenerate a user's API key (admin only).

    Use this when a user loses their API key and cannot authenticate.
    The old key is immediately invalidated.

    Args:
        user_id: The user ID
        db: Database session
        api_key: Admin API key

    Returns:
        The new API key

    Raises:
        HTTPException: If not admin or user not found
    """
    if not is_admin_key(api_key):
        raise HTTPException(
            status_code=403,
            detail="Only admin can regenerate user keys",
        )

    # Check user exists
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(status_code=404, detail=f"User {user_id} not found")

    new_key = await regenerate_api_key(db, user_id)
    await db.commit()

    logger.info("Admin regenerated API key for user", user_id=user_id)

    return RegenerateKeyResponse(api_key=new_key)


@router.get("/{user_id}", response_model=UserResponse)
async def get_user_by_id(
    user_id: str,
    db: DbSession,
    api_key: ApiKey,
    current_user: CurrentUser,
) -> UserResponse:
    """
    Get a user by ID.

    Admin can get any user. Users can only get their own info.

    Args:
        user_id: The user ID to look up
        db: Database session
        api_key: API key
        current_user: The current user (or None for admin)

    Returns:
        The user information

    Raises:
        HTTPException: If user not found or unauthorized
    """
    # Check authorization
    if not is_admin_key(api_key) and (current_user is None or current_user.id != user_id):
        raise HTTPException(
            status_code=403,
            detail="You can only access your own user information",
        )

    # Look up user
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(status_code=404, detail=f"User {user_id} not found")

    return UserResponse(
        id=user.id,
        phone_number=user.phone_number,
        email=user.email,
        display_name=user.display_name,
        timezone=user.timezone,
        is_active=user.is_active,
        created_at=user.created_at,
        last_seen_at=user.last_seen_at,
    )


@router.delete("/{user_id}", status_code=204)
async def delete_user(
    user_id: str,
    db: DbSession,
    api_key: ApiKey,
) -> None:
    """
    Deactivate a user account.

    Only admin can deactivate users. This soft-deletes the user
    (sets is_active=false) rather than hard-deleting.

    Args:
        user_id: The user ID to deactivate
        db: Database session
        api_key: Admin API key

    Raises:
        HTTPException: If not admin or user not found
    """
    if not is_admin_key(api_key):
        raise HTTPException(
            status_code=403,
            detail="Only admin can deactivate users",
        )

    # Check user exists
    result = await db.execute(select(User.id).where(User.id == user_id))
    if result.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail=f"User {user_id} not found")

    await deactivate_user(db, user_id)
    await db.commit()


@router.get("", response_model=list[UserResponse])
async def list_users(
    db: DbSession,
    api_key: ApiKey,
    limit: int = 50,
    offset: int = 0,
    active_only: bool = True,
) -> list[UserResponse]:
    """
    List all users.

    Only admin can list users.

    Args:
        db: Database session
        api_key: Admin API key
        limit: Maximum number of users to return
        offset: Number of users to skip
        active_only: Only return active users

    Returns:
        List of users
    """
    if not is_admin_key(api_key):
        raise HTTPException(
            status_code=403,
            detail="Only admin can list users",
        )

    query = select(User).order_by(User.created_at.desc()).offset(offset).limit(limit)
    if active_only:
        query = query.where(User.is_active == True)  # noqa: E712

    result = await db.execute(query)
    users = result.scalars().all()

    return [
        UserResponse(
            id=u.id,
            phone_number=u.phone_number,
            email=u.email,
            display_name=u.display_name,
            timezone=u.timezone,
            is_active=u.is_active,
            created_at=u.created_at,
            last_seen_at=u.last_seen_at,
        )
        for u in users
    ]
