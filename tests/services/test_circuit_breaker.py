"""Tests for the per-provider circuit breaker state machine."""

import time

import pytest

from app.services.llm.base import CircuitOpenError
from app.services.llm.circuit_breaker import (
    CircuitBreaker,
    get_circuit_breaker,
    reset_all_breakers,
)


@pytest.fixture(autouse=True)
def _clean_breakers():
    """Reset global breaker registry before and after each test."""
    reset_all_breakers()
    yield
    reset_all_breakers()


# ── basic state transitions ──────────────────────────────────────────


def test_closed_allows_calls():
    """New breaker starts CLOSED — is_available returns True."""
    cb = CircuitBreaker("test")
    assert cb.state == "closed"
    assert cb.is_available() is True


def test_success_resets_failures():
    """Failures below threshold are reset by a success."""
    cb = CircuitBreaker("test")
    cb.record_failure()
    cb.record_failure()
    assert cb.failure_count == 2
    cb.record_success()
    assert cb.failure_count == 0
    assert cb.state == "closed"


def test_opens_after_threshold():
    """3 consecutive failures → OPEN."""
    cb = CircuitBreaker("test")
    for _ in range(3):
        cb.record_failure()
    assert cb.state == "open"
    assert cb.failure_count == 3


def test_raises_circuit_open_error():
    """When OPEN and cooldown not elapsed, is_available raises."""
    cb = CircuitBreaker("test")
    for _ in range(3):
        cb.record_failure()
    with pytest.raises(CircuitOpenError):
        cb.is_available()


def test_half_open_after_cooldown():
    """After cooldown_seconds elapsed, state transitions to HALF-OPEN."""
    cb = CircuitBreaker("test")
    for _ in range(3):
        cb.record_failure()

    # Fake the monotonic clock forward past cooldown
    cb._state.opened_at = time.monotonic() - 31.0  # cooldown is 30s
    assert cb.is_available() is True
    assert cb.state == "half_open"


def test_closes_on_probe_success():
    """HALF-OPEN + record_success → CLOSED with zero failures."""
    cb = CircuitBreaker("test")
    for _ in range(3):
        cb.record_failure()
    cb._state.opened_at = time.monotonic() - 31.0
    cb.is_available()  # → half_open
    assert cb.state == "half_open"

    cb.record_success()
    assert cb.state == "closed"
    assert cb.failure_count == 0


def test_reopens_on_probe_failure():
    """HALF-OPEN + record_failure → back to OPEN, cooldown restarts."""
    cb = CircuitBreaker("test")
    for _ in range(3):
        cb.record_failure()
    cb._state.opened_at = time.monotonic() - 31.0
    cb.is_available()  # → half_open

    cb.record_failure()
    assert cb.state == "open"
    # opened_at should be recent (cooldown restarted)
    assert time.monotonic() - cb._state.opened_at < 1.0


# ── registry ─────────────────────────────────────────────────────────


def test_independent_per_provider():
    """Each provider name gets an independent breaker."""
    local = get_circuit_breaker("local")
    openai = get_circuit_breaker("openai")

    for _ in range(3):
        local.record_failure()

    assert local.state == "open"
    assert openai.state == "closed"
    assert openai.is_available() is True


def test_get_circuit_breaker_returns_same_instance():
    """Same name always returns the same CircuitBreaker."""
    a = get_circuit_breaker("local")
    b = get_circuit_breaker("local")
    assert a is b
