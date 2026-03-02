"""FastAPI dependencies."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import (
    get_client_identifier,
    is_admin_key,
    is_user_key,
    verify_api_key,
)
from app.db.models import User
from app.db.session import get_db
from app.services.user_auth import UserDisabledError, get_user_by_api_key, update_last_seen

# Type aliases for common dependencies
DbSession = Annotated[AsyncSession, Depends(get_db)]
ApiKey = Annotated[str, Depends(verify_api_key)]


async def get_current_user(
    db: DbSession,
    api_key: ApiKey,
) -> User | None:
    """
    Get the current authenticated user.

    For admin keys, returns None (admin access, no user context).
    For user keys (napi_...), looks up the user in the database.

    Args:
        db: Database session
        api_key: The verified API key

    Returns:
        The User if using a user key, None if using admin key

    Raises:
        HTTPException: If user key is invalid or user is not found/inactive
    """
    # Admin key - no user context
    if is_admin_key(api_key):
        return None

    # User key - look up in database
    if is_user_key(api_key):
        try:
            user = await get_user_by_api_key(db, api_key)
        except UserDisabledError:
            raise HTTPException(
                status_code=403,
                detail="Your account has been disabled. Please contact support.",
            )

        if user is None:
            raise HTTPException(
                status_code=401,
                detail="Invalid or expired API key.",
                headers={"WWW-Authenticate": "ApiKey"},
            )

        # Update last seen and refresh user to avoid expired attribute errors
        await update_last_seen(db, user.id)
        await db.refresh(user)
        return user

    # Should not reach here if verify_api_key is working correctly
    raise HTTPException(
        status_code=401,
        detail="Invalid API key format.",
        headers={"WWW-Authenticate": "ApiKey"},
    )


async def require_user(
    user: Annotated[User | None, Depends(get_current_user)],
) -> User:
    """
    Require a user context (no admin key allowed).

    Use this dependency when the endpoint requires user-specific data.

    Args:
        user: The current user (or None for admin)

    Returns:
        The User

    Raises:
        HTTPException: If using admin key instead of user key
    """
    if user is None:
        raise HTTPException(
            status_code=403,
            detail="This endpoint requires a user API key, not admin key.",
        )
    return user


# Type aliases for user dependencies
CurrentUser = Annotated[User | None, Depends(get_current_user)]
RequiredUser = Annotated[User, Depends(require_user)]


def get_client_id(request: Request, api_key: ApiKey) -> str:
    """
    Get the client identifier for rate limiting.

    Args:
        request: The incoming request
        api_key: The verified API key

    Returns:
        Client identifier string
    """
    return get_client_identifier(request, api_key)


ClientId = Annotated[str, Depends(get_client_id)]
