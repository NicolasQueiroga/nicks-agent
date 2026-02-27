"""Fast JSON serialization using orjson."""

from typing import Any

import orjson


def json_dumps(obj: Any) -> str:
    """JSON serialize to string. Used for Redis values and SSE formatting."""
    return orjson.dumps(obj).decode("utf-8")


def json_loads(data: str | bytes) -> Any:
    """JSON deserialize from string or bytes."""
    return orjson.loads(data)
