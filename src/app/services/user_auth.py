"""User authentication service with secure API tokens."""

import hashlib
import secrets
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.models import Thread, User

logger = get_logger(__name__)

# Token format: napi_{32 random bytes as hex} = 69 characters total
TOKEN_PREFIX = "napi_"
TOKEN_BYTES = 32


def generate_api_key() -> str:
    """
    Generate a new API key for a user.

    Format: napi_{64 hex characters}
    Example: napi_a1b2c3d4e5f6...

    Returns:
        The plaintext API key (store this, it cannot be recovered)
    """
    random_bytes = secrets.token_hex(TOKEN_BYTES)
    return f"{TOKEN_PREFIX}{random_bytes}"


def hash_api_key(api_key: str) -> str:
    """
    Hash an API key for secure storage.

    Uses SHA-256 for fast lookup (we don't need slow hashing like Argon2
    since API keys are high-entropy random strings, not user passwords).

    Args:
        api_key: The plaintext API key

    Returns:
        The hashed key for storage
    """
    return hashlib.sha256(api_key.encode()).hexdigest()


def verify_api_key(api_key: str, stored_hash: str) -> bool:
    """
    Verify an API key against its stored hash.

    Args:
        api_key: The plaintext API key to verify
        stored_hash: The stored hash

    Returns:
        True if the key matches
    """
    return secrets.compare_digest(hash_api_key(api_key), stored_hash)


class UserDisabledError(Exception):
    """Raised when a user account is disabled."""

    pass


async def get_user_by_api_key(
    db: AsyncSession,
    api_key: str,
) -> User | None:
    """
    Look up a user by their API key.

    Args:
        db: Database session
        api_key: The plaintext API key

    Returns:
        The User if found and active, None otherwise

    Raises:
        UserDisabledError: If user exists but is disabled
    """
    if not api_key.startswith(TOKEN_PREFIX):
        return None

    key_hash = hash_api_key(api_key)
    result = await db.execute(select(User).where(User.api_key_hash == key_hash))
    user = result.scalar_one_or_none()

    if user is None:
        return None

    if not user.is_active:
        raise UserDisabledError()

    return user


async def get_user_by_phone(
    db: AsyncSession,
    phone_number: str,
) -> User | None:
    """
    Look up a user by phone number.

    Args:
        db: Database session
        phone_number: E.164 format phone number

    Returns:
        The User if found, None otherwise
    """
    result = await db.execute(
        select(User).where(User.phone_number == phone_number, User.is_active == True)  # noqa: E712
    )
    return result.scalar_one_or_none()


async def get_user_by_email(
    db: AsyncSession,
    email: str,
) -> User | None:
    """
    Look up a user by email.

    Args:
        db: Database session
        email: Email address

    Returns:
        The User if found, None otherwise
    """
    result = await db.execute(
        select(User).where(User.email == email.lower(), User.is_active == True)  # noqa: E712
    )
    return result.scalar_one_or_none()


async def create_user(
    db: AsyncSession,
    phone_number: str | None = None,
    email: str | None = None,
    display_name: str | None = None,
    timezone: str = "UTC",
    preferences: dict[str, Any] | None = None,
) -> tuple[User, str]:
    """
    Create a new user with a generated API key.

    At least one of phone_number or email must be provided.

    Args:
        db: Database session
        phone_number: E.164 format phone number
        email: Email address
        display_name: Display name
        timezone: User's timezone
        preferences: User preferences dict

    Returns:
        Tuple of (User, plaintext_api_key)

    Raises:
        ValueError: If neither phone_number nor email is provided
    """
    if not phone_number and not email:
        raise ValueError("At least one of phone_number or email must be provided")

    # Generate API key
    api_key = generate_api_key()
    api_key_hash = hash_api_key(api_key)

    # Create user
    user = User(
        phone_number=phone_number,
        email=email.lower() if email else None,
        display_name=display_name,
        timezone=timezone,
        preferences=preferences or {},
        api_key_hash=api_key_hash,
    )
    db.add(user)
    await db.flush()

    # Create main thread for the user
    main_thread = Thread(
        user_id=user.id,
        title="Main",
        is_main=True,
    )
    db.add(main_thread)
    await db.flush()

    logger.info(
        "user_created",
        user_id=user.id,
        phone=phone_number[:6] + "***" if phone_number else None,
        email=email.split("@")[0][:3] + "***@" + email.split("@")[1] if email else None,
    )

    return user, api_key


async def regenerate_api_key(
    db: AsyncSession,
    user_id: str,
) -> str:
    """
    Regenerate a user's API key.

    The old key is immediately invalidated.

    Args:
        db: Database session
        user_id: The user's ID

    Returns:
        The new plaintext API key
    """
    api_key = generate_api_key()
    api_key_hash = hash_api_key(api_key)

    await db.execute(update(User).where(User.id == user_id).values(api_key_hash=api_key_hash))

    logger.info("api_key_regenerated", user_id=user_id)
    return api_key


async def update_last_seen(
    db: AsyncSession,
    user_id: str,
) -> None:
    """
    Update a user's last_seen_at timestamp.

    Args:
        db: Database session
        user_id: The user's ID
    """
    await db.execute(update(User).where(User.id == user_id).values(last_seen_at=datetime.now(UTC)))


async def get_or_create_user_by_phone(
    db: AsyncSession,
    phone_number: str,
    display_name: str | None = None,
) -> tuple[User, str | None]:
    """
    Get or create a user by phone number.

    Used for WhatsApp/Telegram integration where phone = identity.

    Args:
        db: Database session
        phone_number: E.164 format phone number
        display_name: Display name for new users

    Returns:
        Tuple of (User, plaintext_api_key or None if existing user)
    """
    user = await get_user_by_phone(db, phone_number)
    if user:
        return user, None

    return await create_user(
        db,
        phone_number=phone_number,
        display_name=display_name,
    )


async def get_user_main_thread(
    db: AsyncSession,
    user_id: str,
) -> Thread | None:
    """
    Get a user's main (eternal) thread.

    Args:
        db: Database session
        user_id: The user's ID

    Returns:
        The main Thread or None
    """
    result = await db.execute(
        select(Thread).where(Thread.user_id == user_id, Thread.is_main == True)  # noqa: E712
    )
    return result.scalar_one_or_none()


async def deactivate_user(
    db: AsyncSession,
    user_id: str,
) -> None:
    """
    Deactivate a user account.

    Args:
        db: Database session
        user_id: The user's ID
    """
    await db.execute(update(User).where(User.id == user_id).values(is_active=False))
    logger.info("user_deactivated", user_id=user_id)


async def set_user_admin(
    db: AsyncSession,
    user_id: str,
    is_admin: bool,
) -> None:
    """
    Set or remove admin privileges for a user.

    Args:
        db: Database session
        user_id: The user's ID
        is_admin: Whether the user should be admin
    """
    await db.execute(update(User).where(User.id == user_id).values(is_admin=is_admin))
    logger.info("user_admin_updated", user_id=user_id, is_admin=is_admin)


async def get_admin_count(db: AsyncSession) -> int:
    """
    Count the number of admin users.

    Args:
        db: Database session

    Returns:
        Number of admin users
    """
    from sqlalchemy import func

    result = await db.execute(
        select(func.count(User.id)).where(User.is_admin == True, User.is_active == True)  # noqa: E712
    )
    return result.scalar() or 0


async def create_admin_user(
    db: AsyncSession,
    email: str,
    display_name: str | None = None,
) -> tuple[User, str]:
    """
    Create the first admin user.

    Args:
        db: Database session
        email: Admin's email
        display_name: Admin's display name

    Returns:
        Tuple of (User, plaintext_api_key)
    """
    user, api_key = await create_user(
        db,
        email=email,
        display_name=display_name or "Admin",
    )

    # Set as admin
    await db.execute(update(User).where(User.id == user.id).values(is_admin=True))
    await db.flush()
    await db.refresh(user)

    logger.info("admin_user_created", user_id=user.id, email=email)

    return user, api_key


async def activate_user(
    db: AsyncSession,
    user_id: str,
) -> None:
    """
    Reactivate a user account.

    Args:
        db: Database session
        user_id: The user's ID
    """
    await db.execute(update(User).where(User.id == user_id).values(is_active=True))
    logger.info("user_activated", user_id=user_id)
