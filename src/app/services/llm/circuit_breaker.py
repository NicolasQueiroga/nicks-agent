"""Per-provider circuit breaker for LLM fallback chain.

Prevents hammering a dead provider by tracking consecutive failures and
temporarily short-circuiting requests when a threshold is exceeded.

States
------
CLOSED    – normal operation, calls pass through
OPEN      – provider failed ``failure_threshold`` times in a row; calls
            are rejected immediately with ``CircuitOpenError``
HALF-OPEN – after ``cooldown_seconds`` in OPEN, one *probe* call is
            allowed through; success → CLOSED, failure → OPEN (restart)

State is **in-process** (module-level dict keyed by provider name).
Each async worker / Celery process maintains its own view, which is the
correct granularity: a local-LLM outage is observable per-process, and
we avoid a Redis round-trip on every LLM call.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Literal

from app.core.config import get_settings
from app.core.logging import get_logger
from app.services.llm.base import CircuitOpenError

logger = get_logger(__name__)

# ── state ────────────────────────────────────────────────────────────

_breakers: dict[str, CircuitBreaker] = {}


@dataclass
class _CircuitState:
    """Mutable state bag for one circuit breaker."""

    failures: int = 0
    state: Literal["closed", "open", "half_open"] = "closed"
    opened_at: float = 0.0  # monotonic timestamp when OPEN was entered


# ── public API ───────────────────────────────────────────────────────


class CircuitBreaker:
    """Lightweight circuit breaker for a single named provider."""

    def __init__(self, name: str) -> None:
        self._name = name
        self._state = _CircuitState()
        settings = get_settings()
        self._failure_threshold: int = settings.circuit_breaker_failure_threshold
        self._cooldown: float = settings.circuit_breaker_cooldown_seconds

    # -- queries -------------------------------------------------------

    @property
    def name(self) -> str:
        return self._name

    @property
    def state(self) -> Literal["closed", "open", "half_open"]:
        return self._state.state

    @property
    def failure_count(self) -> int:
        return self._state.failures

    def is_available(self) -> bool:
        """Return ``True`` if a call should be attempted.

        Raises ``CircuitOpenError`` when the circuit is OPEN and the
        cooldown has not yet elapsed.
        """
        s = self._state

        if s.state == "closed":
            return True

        if s.state == "open":
            elapsed = time.monotonic() - s.opened_at
            if elapsed >= self._cooldown:
                # Transition to HALF-OPEN — allow exactly one probe
                s.state = "half_open"
                logger.info(
                    "llm_circuit_half_open_probe",
                    provider=self._name,
                    failure_count=s.failures,
                    cooldown_elapsed=round(elapsed, 1),
                )
                return True
            raise CircuitOpenError(
                f"{self._name} circuit is open ({s.failures} consecutive failures, "
                f"{round(self._cooldown - elapsed, 1)}s remaining)",
                provider=self._name,
            )

        # HALF-OPEN — probe in flight, allow it
        return True

    # -- recording -----------------------------------------------------

    def record_success(self) -> None:
        """Record a successful call — reset to CLOSED."""
        s = self._state
        was_half_open = s.state == "half_open"
        s.failures = 0
        s.state = "closed"
        if was_half_open:
            logger.info("llm_circuit_closed", provider=self._name)

    def record_failure(self) -> None:
        """Record a failed call — open if threshold reached."""
        s = self._state
        s.failures += 1

        if s.state == "half_open":
            # Probe failed — reopen
            s.state = "open"
            s.opened_at = time.monotonic()
            logger.warning(
                "llm_circuit_opened",
                provider=self._name,
                failure_count=s.failures,
                reason="half_open_probe_failed",
            )
            return

        if s.failures >= self._failure_threshold and s.state == "closed":
            s.state = "open"
            s.opened_at = time.monotonic()
            logger.warning(
                "llm_circuit_opened",
                provider=self._name,
                failure_count=s.failures,
                reason="threshold_exceeded",
            )

    # -- internals (testing) -------------------------------------------

    def _reset(self) -> None:
        """Reset state to CLOSED with zero failures (for tests only)."""
        self._state = _CircuitState()


def get_circuit_breaker(name: str) -> CircuitBreaker:
    """Get or create the circuit breaker for *name* (e.g. ``"local"``, ``"openai"``)."""
    if name not in _breakers:
        _breakers[name] = CircuitBreaker(name)
    return _breakers[name]


def reset_all_breakers() -> None:
    """Reset every breaker to CLOSED (for tests only)."""
    for cb in _breakers.values():
        cb._reset()
    _breakers.clear()
