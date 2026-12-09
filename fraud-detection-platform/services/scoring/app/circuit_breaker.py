"""
Circuit breaker around the ML model scoring call.
States: CLOSED (normal) → OPEN (failing) → HALF_OPEN (testing recovery)
Falls back to rules-only scoring when OPEN.
"""
from __future__ import annotations

import time
from enum import Enum

import structlog

logger = structlog.get_logger(__name__)


class CBState(Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    def __init__(self, failure_threshold: int = 5, recovery_timeout: int = 30):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self._state = CBState.CLOSED
        self._failure_count = 0
        self._last_failure_time: float = 0.0

    @property
    def state(self) -> CBState:
        if self._state == CBState.OPEN:
            if time.monotonic() - self._last_failure_time >= self.recovery_timeout:
                self._state = CBState.HALF_OPEN
                logger.info("circuit_breaker_half_open")
        return self._state

    def is_open(self) -> bool:
        return self.state == CBState.OPEN

    def record_success(self) -> None:
        self._failure_count = 0
        if self._state != CBState.CLOSED:
            logger.info("circuit_breaker_closed")
        self._state = CBState.CLOSED

    def record_failure(self) -> None:
        self._failure_count += 1
        self._last_failure_time = time.monotonic()
        if self._failure_count >= self.failure_threshold:
            if self._state != CBState.OPEN:
                logger.warning(
                    "circuit_breaker_opened",
                    failures=self._failure_count,
                )
            self._state = CBState.OPEN


# Singleton instance
_circuit_breaker: CircuitBreaker | None = None


def get_circuit_breaker(failure_threshold: int = 5, recovery_timeout: int = 30) -> CircuitBreaker:
    global _circuit_breaker
    if _circuit_breaker is None:
        _circuit_breaker = CircuitBreaker(failure_threshold, recovery_timeout)
    return _circuit_breaker
