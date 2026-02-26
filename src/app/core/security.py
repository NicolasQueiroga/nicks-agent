"""Security utilities for API authentication."""

from fastapi import HTTPException, Request, Security
from fastapi.security import APIKeyHeader

from app.core.config import settings

# API Key header scheme
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def verify_api_key(
    _request: Request,
    api_key: str | None = Security(api_key_header),
) -> str:
    """
    Verify the API key from request header.

    Args:
        request: The incoming request
        api_key: The API key from X-API-Key header

    Returns:
        The verified API key

    Raises:
        HTTPException: If API key is missing or invalid
    """
    if api_key is None:
        raise HTTPException(
            status_code=401,
            detail="Missing API key. Provide X-API-Key header.",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    if api_key != settings.api_key:
        raise HTTPException(
            status_code=401,
            detail="Invalid API key.",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    return api_key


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
        return f"key:{api_key[:8]}"  # Use first 8 chars of key

    # Get client IP, considering proxy headers
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        # Take the first IP in the chain (original client)
        client_ip = forwarded.split(",")[0].strip()
    else:
        client_ip = request.client.host if request.client else "unknown"

    return f"ip:{client_ip}"
