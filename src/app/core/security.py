"""Security utilities for API authentication."""

from fastapi import HTTPException, Request, Security
from fastapi.security import APIKeyHeader

from app.core.config import settings

# API Key header scheme
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

# User token prefix
USER_TOKEN_PREFIX = "napi_"


async def verify_api_key(
    request: Request,
    api_key: str | None = Security(api_key_header),
) -> str:
    """
    Verify the API key from request header or query parameter.

    Supports two types of keys:
    1. Admin key (from env) - for administrative access
    2. User keys (napi_...) - verified against database in deps.py

    This function only validates that a key is present and is either
    the admin key or has the correct user key format.
    The actual user lookup happens in the get_current_user dependency.

    Also accepts api_key as a query parameter for SSE connections
    (browsers can't set custom headers with EventSource).

    Args:
        request: The incoming request
        api_key: The API key from X-API-Key header

    Returns:
        The API key (not yet verified for user keys)

    Raises:
        HTTPException: If API key is missing or malformed
    """
    # Also check query params for SSE connections
    if api_key is None:
        api_key = request.query_params.get("api_key")

    if api_key is None:
        raise HTTPException(
            status_code=401,
            detail="Missing API key. Provide X-API-Key header or api_key query param.",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    # Admin key check (backward compatibility)
    if api_key == settings.api_key:
        return api_key

    # User key format check
    if api_key.startswith(USER_TOKEN_PREFIX):
        # Format looks valid, actual verification happens in get_current_user
        return api_key

    # Invalid key
    raise HTTPException(
        status_code=401,
        detail="Invalid API key.",
        headers={"WWW-Authenticate": "ApiKey"},
    )


def is_admin_key(api_key: str) -> bool:
    """
    Check if the API key is the admin key.

    Args:
        api_key: The API key to check

    Returns:
        True if this is the admin key
    """
    return api_key == settings.api_key


def is_user_key(api_key: str) -> bool:
    """
    Check if the API key is a user key.

    Args:
        api_key: The API key to check

    Returns:
        True if this is a user key format
    """
    return api_key.startswith(USER_TOKEN_PREFIX)


def get_client_identifier(request: Request, api_key: str | None = None) -> str:
    """
    Get a unique identifier for the client for rate limiting.

    Prefers API key, falls back to IP address.

    Args:
        request: The incoming request
        api_key: Optional API key

    Returns:
        A string identifier for rate limiting
    """
    if api_key:
        # Use first 12 chars for user keys (includes prefix), 8 for admin
        prefix_len = 12 if api_key.startswith(USER_TOKEN_PREFIX) else 8
        return f"key:{api_key[:prefix_len]}"

    # Get client IP, considering proxy headers
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        # Take the first IP in the chain (original client)
        client_ip = forwarded.split(",")[0].strip()
    else:
        client_ip = request.client.host if request.client else "unknown"

    return f"ip:{client_ip}"
