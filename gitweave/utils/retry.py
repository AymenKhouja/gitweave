"""Retry utilities for network operations.

This module provides a decorator for automatically retrying operations that may fail
due to transient network errors. It implements exponential backoff to avoid
overwhelming servers during temporary outages.

Example:
    >>> from gitweave.utils.retry import retry_on_network_error
    >>>
    >>> @retry_on_network_error(max_attempts=3, delay=1.0, backoff=2.0)
    ... def fetch_data() -> dict:
    ...     return requests.get("https://api.example.com/data").json()

The decorator supports:
- Configurable maximum retry attempts
- Configurable initial delay between retries
- Exponential backoff multiplier
- Configurable exception types to retry on
- Logging of retry attempts
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from functools import wraps
from typing import ParamSpec, TypeVar

logger = logging.getLogger(__name__)

# Type variables for generic decorator signature
P = ParamSpec("P")
T = TypeVar("T")

# Default exceptions that indicate transient network errors
DEFAULT_NETWORK_EXCEPTIONS: tuple[type[Exception], ...] = (
    ConnectionError,
    TimeoutError,
    OSError,  # Covers various low-level network errors
)


class RetryConfig:
    """Configuration for retry behavior.

    Attributes:
        max_attempts: Maximum number of retry attempts (including initial attempt).
        delay: Initial delay between retries in seconds.
        backoff: Multiplier for delay after each retry.
        exceptions: Tuple of exception types that trigger a retry.

    Example:
        >>> config = RetryConfig(max_attempts=5, delay=0.5, backoff=3.0)
        >>> config.max_attempts
        5
    """

    __slots__ = ("backoff", "delay", "exceptions", "max_attempts")

    def __init__(
        self,
        max_attempts: int = 3,
        delay: float = 1.0,
        backoff: float = 2.0,
        exceptions: tuple[type[Exception], ...] = DEFAULT_NETWORK_EXCEPTIONS,
    ) -> None:
        """Initialize retry configuration.

        Args:
            max_attempts: Maximum number of attempts (must be >= 1).
            delay: Initial delay between retries in seconds (must be >= 0).
            backoff: Multiplier applied to delay after each retry (must be >= 1).
            exceptions: Tuple of exception types that trigger retries.

        Raises:
            ValueError: If max_attempts < 1, delay < 0, or backoff < 1.
        """
        if max_attempts < 1:
            raise ValueError(f"max_attempts must be >= 1, got {max_attempts}")
        if delay < 0:
            raise ValueError(f"delay must be >= 0, got {delay}")
        if backoff < 1:
            raise ValueError(f"backoff must be >= 1, got {backoff}")

        self.max_attempts = max_attempts
        self.delay = delay
        self.backoff = backoff
        self.exceptions = exceptions


def retry_on_network_error(
    max_attempts: int = 3,
    delay: float = 1.0,
    backoff: float = 2.0,
    exceptions: tuple[type[Exception], ...] = DEFAULT_NETWORK_EXCEPTIONS,
) -> Callable[[Callable[P, T]], Callable[P, T]]:
    """Decorator to retry operations on network errors.

    Implements exponential backoff for retrying operations that may fail due to
    transient network issues. The decorator logs each retry attempt at DEBUG level
    and logs when max attempts are exceeded at WARNING level.

    Args:
        max_attempts: Maximum number of attempts (including the initial attempt).
            Default is 3. Must be at least 1.
        delay: Initial delay between retries in seconds. Default is 1.0.
            Must be non-negative.
        backoff: Multiplier for delay after each retry. Default is 2.0.
            For example, with delay=1.0 and backoff=2.0:
            - After attempt 1: wait 1.0 seconds
            - After attempt 2: wait 2.0 seconds
            - After attempt 3: wait 4.0 seconds
            Must be at least 1.0.
        exceptions: Tuple of exception types to retry on.
            Defaults to (ConnectionError, TimeoutError, OSError).

    Returns:
        A decorator that wraps functions with retry logic.

    Raises:
        ValueError: If max_attempts < 1, delay < 0, or backoff < 1.

    Example:
        >>> @retry_on_network_error(max_attempts=3, delay=1.0)
        ... def unreliable_operation() -> str:
        ...     # This might fail transiently
        ...     return fetch_remote_data()

        >>> # With custom exceptions
        >>> @retry_on_network_error(
        ...     max_attempts=5,
        ...     exceptions=(ConnectionError, TimeoutError, IOError)
        ... )
        ... def another_operation() -> None:
        ...     pass
    """
    # Validate configuration early
    config = RetryConfig(
        max_attempts=max_attempts,
        delay=delay,
        backoff=backoff,
        exceptions=exceptions,
    )

    def decorator(func: Callable[P, T]) -> Callable[P, T]:
        @wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            last_exception: Exception | None = None
            current_delay = config.delay

            for attempt in range(config.max_attempts):
                try:
                    return func(*args, **kwargs)
                except config.exceptions as e:
                    last_exception = e
                    attempts_remaining = config.max_attempts - attempt - 1

                    if attempts_remaining > 0:
                        logger.debug(
                            "Attempt %d/%d for %s failed with %s: %s. "
                            "Retrying in %.2f seconds...",
                            attempt + 1,
                            config.max_attempts,
                            func.__name__,
                            type(e).__name__,
                            str(e),
                            current_delay,
                        )
                        time.sleep(current_delay)
                        current_delay *= config.backoff
                    else:
                        logger.warning(
                            "All %d attempts for %s failed. Last error: %s: %s",
                            config.max_attempts,
                            func.__name__,
                            type(e).__name__,
                            str(e),
                        )

            # Re-raise the last exception if all attempts failed
            if last_exception is not None:
                raise last_exception

            # This should never be reached, but satisfies type checker
            raise RuntimeError("Retry logic error: no exception to re-raise")

        return wrapper

    return decorator


__all__ = [
    "DEFAULT_NETWORK_EXCEPTIONS",
    "RetryConfig",
    "retry_on_network_error",
]
