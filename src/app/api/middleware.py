"""Pure ASGI middleware for rate limiting, request tracking, and logging."""

from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.json import json_dumps
from app.core.logging import get_logger, set_request_id
from app.core.security import get_client_identifier, is_admin_key
from app.services.redis.ratelimit import check_rate_limit

logger = get_logger(__name__)


class RequestIdMiddleware:
    """Pure ASGI middleware to add request ID to all requests."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        # Extract request ID from headers
        headers = dict(scope.get("headers", []))
        request_id_header = headers.get(b"x-request-id")
        incoming_id = request_id_header.decode() if request_id_header else None
        request_id = set_request_id(incoming_id)

        # Wrap send to inject X-Request-ID into response headers
        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", request_id.encode()))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_request_id)


class RateLimitMiddleware:
    """
    Pure ASGI middleware for rate limiting.

    Applies rate limiting based on API key or IP address.
    Skips rate limiting for health check and docs endpoints.
    """

    SKIP_PATHS = {"/health", "/health/ready", "/docs", "/redoc", "/openapi.json"}

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Skip rate limiting for certain paths
        path = scope.get("path", "")
        if path in self.SKIP_PATHS:
            await self.app(scope, receive, send)
            return

        # Extract API key from headers or query params
        headers = dict(scope.get("headers", []))
        api_key_header = headers.get(b"x-api-key")
        api_key = api_key_header.decode() if api_key_header else None

        # Also check query params for api_key (used by SSE endpoints where
        # browsers can't set custom headers). SECURITY: these keys appear in
        # proxy access logs - production deployments must configure log redaction.
        if not api_key:
            query_string = scope.get("query_string", b"").decode()
            for param in query_string.split("&"):
                if param.startswith("api_key="):
                    api_key = param.split("=", 1)[1]
                    break

        # Skip rate limiting for admin API key
        if api_key and is_admin_key(api_key):
            await self.app(scope, receive, send)
            return

        # Build a minimal Request for get_client_identifier
        request = Request(scope)
        identifier = get_client_identifier(request, api_key)

        # Check rate limit (fail open if Redis is unavailable)
        try:
            allowed, remaining, retry_after = await check_rate_limit(identifier)
        except Exception:
            logger.warning("rate_limit_redis_unavailable", identifier=identifier, path=path)
            allowed, remaining, retry_after = True, -1, 0

        if not allowed:
            logger.warning(
                "rate_limit_blocked",
                identifier=identifier,
                path=path,
                retry_after=retry_after,
            )
            # Send 429 response directly
            body = json_dumps({"detail": "Rate limit exceeded"}).encode()
            await send(
                {
                    "type": "http.response.start",
                    "status": 429,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"retry-after", str(retry_after).encode()),
                        (b"x-ratelimit-remaining", b"0"),
                        (b"content-length", str(len(body)).encode()),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return

        # Add rate limit header to response
        async def send_with_ratelimit(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers.append((b"x-ratelimit-remaining", str(remaining).encode()))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_ratelimit)


class LoggingMiddleware:
    """Pure ASGI middleware for request/response logging."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "")
        client = scope.get("client")
        client_host = client[0] if client else "unknown"

        logger.info(
            "request_started",
            method=method,
            path=path,
            client=client_host,
        )

        status_code = 0

        async def send_with_logging(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message.get("status", 0)
            elif message["type"] == "http.response.body" and not message.get("more_body", False):
                # Log completion only on final chunk (SSE-safe)
                logger.info(
                    "request_completed",
                    method=method,
                    path=path,
                    status_code=status_code,
                )
            await send(message)

        await self.app(scope, receive, send_with_logging)
