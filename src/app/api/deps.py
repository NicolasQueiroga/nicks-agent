"""FastAPI dependencies."""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_client_identifier, verify_api_key
from app.db.session import get_db

# Type aliases for common dependencies
DbSession = Annotated[AsyncSession, Depends(get_db)]
ApiKey = Annotated[str, Depends(verify_api_key)]


def get_client_id(request: Request, api_key: str = Depends(verify_api_key)) -> str:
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
