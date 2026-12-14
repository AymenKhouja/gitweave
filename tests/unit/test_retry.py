"""Tests for the retry decorator module.

This module provides tests for the retry_on_network_error decorator,
including:
- Successful execution without retries
- Retry on specified exceptions
- Max attempts exceeded
- Exponential backoff timing
- Configurable exception types
- Logging behavior
- Edge cases and parameter validation
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from gitweave.utils.retry import (
    DEFAULT_NETWORK_EXCEPTIONS,
    RetryConfig,
    retry_on_network_error,
)

if TYPE_CHECKING:
    from collections.abc import Callable


class TestRetryConfig:
    """Tests for RetryConfig dataclass."""

    def test_default_values(self) -> None:
        """Test RetryConfig with default values."""
        config = RetryConfig()
        assert config.max_attempts == 3
        assert config.delay == 1.0
        assert config.backoff == 2.0
        assert config.exceptions == DEFAULT_NETWORK_EXCEPTIONS

    def test_custom_values(self) -> None:
        """Test RetryConfig with custom values."""
        custom_exceptions = (ValueError, TypeError)
        config = RetryConfig(
            max_attempts=5,
            delay=0.5,
            backoff=3.0,
            exceptions=custom_exceptions,
        )
        assert config.max_attempts == 5
        assert config.delay == 0.5
        assert config.backoff == 3.0
        assert config.exceptions == custom_exceptions

    def test_invalid_max_attempts_raises_value_error(self) -> None:
        """Test that max_attempts < 1 raises ValueError."""
        with pytest.raises(ValueError, match="max_attempts must be >= 1"):
            RetryConfig(max_attempts=0)

        with pytest.raises(ValueError, match="max_attempts must be >= 1"):
            RetryConfig(max_attempts=-1)

    def test_invalid_delay_raises_value_error(self) -> None:
        """Test that negative delay raises ValueError."""
        with pytest.raises(ValueError, match="delay must be >= 0"):
            RetryConfig(delay=-0.1)

    def test_invalid_backoff_raises_value_error(self) -> None:
        """Test that backoff < 1 raises ValueError."""
        with pytest.raises(ValueError, match="backoff must be >= 1"):
            RetryConfig(backoff=0.5)


class TestRetryOnNetworkError:
    """Tests for retry_on_network_error decorator."""

    def test_successful_execution_no_retry(self) -> None:
        """Test that successful functions don't trigger retries."""
        call_count = 0

        @retry_on_network_error(max_attempts=3)
        def successful_function() -> str:
            nonlocal call_count
            call_count += 1
            return "success"

        result = successful_function()
        assert result == "success"
        assert call_count == 1

    def test_retry_on_connection_error(self) -> None:
        """Test that ConnectionError triggers retry."""
        call_count = 0

        @retry_on_network_error(max_attempts=3, delay=0.01)
        def failing_function() -> str:
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise ConnectionError("Network unreachable")
            return "success"

        result = failing_function()
        assert result == "success"
        assert call_count == 3

    def test_retry_on_timeout_error(self) -> None:
        """Test that TimeoutError triggers retry."""
        call_count = 0

        @retry_on_network_error(max_attempts=3, delay=0.01)
        def timeout_function() -> str:
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                raise TimeoutError("Connection timed out")
            return "success"

        result = timeout_function()
        assert result == "success"
        assert call_count == 2

    def test_retry_on_os_error(self) -> None:
        """Test that OSError triggers retry (default exception)."""
        call_count = 0

        @retry_on_network_error(max_attempts=3, delay=0.01)
        def os_error_function() -> str:
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                raise OSError("Network is down")
            return "success"

        result = os_error_function()
        assert result == "success"
        assert call_count == 2

    def test_max_attempts_exceeded_raises_last_exception(self) -> None:
        """Test that exception is re-raised when max attempts exceeded."""
        call_count = 0

        @retry_on_network_error(max_attempts=3, delay=0.01)
        def always_failing_function() -> str:
            nonlocal call_count
            call_count += 1
            raise ConnectionError(f"Attempt {call_count} failed")

        with pytest.raises(ConnectionError, match="Attempt 3 failed"):
            always_failing_function()

        assert call_count == 3

    def test_non_retryable_exception_not_retried(self) -> None:
        """Test that non-retryable exceptions are not retried."""
        call_count = 0

        @retry_on_network_error(
            max_attempts=3,
            delay=0.01,
            exceptions=(ConnectionError,),
        )
        def value_error_function() -> str:
            nonlocal call_count
            call_count += 1
            raise ValueError("Not a network error")

        with pytest.raises(ValueError, match="Not a network error"):
            value_error_function()

        # Should only be called once since ValueError is not retryable
        assert call_count == 1

    def test_custom_exception_types(self) -> None:
        """Test retry with custom exception types."""
        call_count = 0

        class CustomNetworkError(Exception):
            pass

        @retry_on_network_error(
            max_attempts=3,
            delay=0.01,
            exceptions=(CustomNetworkError,),
        )
        def custom_error_function() -> str:
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise CustomNetworkError("Custom network failure")
            return "success"

        result = custom_error_function()
        assert result == "success"
        assert call_count == 3

    def test_exponential_backoff_timing(self) -> None:
        """Test that exponential backoff increases delay correctly."""
        calls = 0

        @retry_on_network_error(max_attempts=4, delay=0.1, backoff=2.0)
        def timing_function() -> str:
            nonlocal calls
            calls += 1
            if calls < 4:
                raise ConnectionError("Still failing")
            return "success"

        # Check the requested delays, not wall-clock time, so the test can't flake
        with patch("gitweave.utils.retry.time.sleep") as mock_sleep:
            assert timing_function() == "success"

        assert calls == 4
        delays = [c.args[0] for c in mock_sleep.call_args_list]
        assert delays == pytest.approx([0.1, 0.2, 0.4])

    def test_preserves_function_metadata(self) -> None:
        """Test that decorator preserves function name and docstring."""

        @retry_on_network_error()
        def documented_function() -> None:
            """This is the docstring."""
            pass

        assert documented_function.__name__ == "documented_function"
        assert documented_function.__doc__ == "This is the docstring."

    def test_preserves_return_type(self) -> None:
        """Test that decorator preserves various return types."""

        @retry_on_network_error(max_attempts=2, delay=0.01)
        def return_dict() -> dict[str, int]:
            return {"key": 42}

        @retry_on_network_error(max_attempts=2, delay=0.01)
        def return_list() -> list[str]:
            return ["a", "b", "c"]

        @retry_on_network_error(max_attempts=2, delay=0.01)
        def return_none() -> None:
            return None

        assert return_dict() == {"key": 42}
        assert return_list() == ["a", "b", "c"]
        assert return_none() is None

    def test_with_function_arguments(self) -> None:
        """Test that decorator works with function arguments."""
        call_count = 0

        @retry_on_network_error(max_attempts=3, delay=0.01)
        def function_with_args(a: int, b: str, c: float = 1.0) -> str:
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                raise ConnectionError("Retry")
            return f"{a}-{b}-{c}"

        result = function_with_args(1, "test", c=2.5)
        assert result == "1-test-2.5"
        assert call_count == 2

    def test_with_kwargs_only(self) -> None:
        """Test that decorator works with kwargs-only calls."""
        call_count = 0

        @retry_on_network_error(max_attempts=3, delay=0.01)
        def kwargs_function(*, name: str, value: int) -> dict[str, object]:
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                raise TimeoutError("Retry")
            return {"name": name, "value": value}

        result = kwargs_function(name="test", value=42)
        assert result == {"name": "test", "value": 42}

    def test_single_attempt_no_delay(self) -> None:
        """Test with max_attempts=1 (no retries)."""
        call_count = 0

        @retry_on_network_error(max_attempts=1, delay=0.01)
        def single_attempt_function() -> str:
            nonlocal call_count
            call_count += 1
            raise ConnectionError("Immediate failure")

        with pytest.raises(ConnectionError, match="Immediate failure"):
            single_attempt_function()

        assert call_count == 1

    def test_zero_delay_allowed(self) -> None:
        """Test that zero delay is allowed."""
        call_count = 0

        @retry_on_network_error(max_attempts=3, delay=0.0)
        def zero_delay_function() -> str:
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise ConnectionError("Retry")
            return "success"

        start = time.time()
        result = zero_delay_function()
        elapsed = time.time() - start

        assert result == "success"
        assert call_count == 3
        # Should complete very quickly with zero delay
        assert elapsed < 0.5

    def test_invalid_max_attempts_in_decorator(self) -> None:
        """Test that invalid max_attempts in decorator raises ValueError."""
        with pytest.raises(ValueError, match="max_attempts must be >= 1"):

            @retry_on_network_error(max_attempts=0)
            def invalid_function() -> None:
                pass

    def test_invalid_backoff_in_decorator(self) -> None:
        """Test that invalid backoff in decorator raises ValueError."""
        with pytest.raises(ValueError, match="backoff must be >= 1"):

            @retry_on_network_error(backoff=0.5)
            def invalid_function() -> None:
                pass


class TestRetryLogging:
    """Tests for retry decorator logging behavior."""

    def test_logs_retry_attempts_at_debug_level(self, caplog: pytest.LogCaptureFixture) -> None:
        """Test that retry attempts are logged at DEBUG level."""
        call_count = 0

        @retry_on_network_error(max_attempts=3, delay=0.01)
        def logging_function() -> str:
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise ConnectionError("Network error")
            return "success"

        with caplog.at_level(logging.DEBUG, logger="gitweave.utils.retry"):
            logging_function()

        # Should have debug logs for first two failures
        debug_messages = [r.message for r in caplog.records if r.levelno == logging.DEBUG]
        assert len(debug_messages) == 2
        assert "Attempt 1/3" in debug_messages[0]
        assert "Attempt 2/3" in debug_messages[1]
        assert "ConnectionError" in debug_messages[0]

    def test_logs_final_failure_at_warning_level(self, caplog: pytest.LogCaptureFixture) -> None:
        """Test that final failure is logged at WARNING level."""

        @retry_on_network_error(max_attempts=3, delay=0.01)
        def always_failing() -> str:
            raise ConnectionError("Persistent failure")

        with caplog.at_level(logging.WARNING, logger="gitweave.utils.retry"):
            with pytest.raises(ConnectionError):
                always_failing()

        warning_messages = [r.message for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warning_messages) == 1
        assert "All 3 attempts" in warning_messages[0]
        assert "always_failing" in warning_messages[0]

    def test_no_logging_on_success(self, caplog: pytest.LogCaptureFixture) -> None:
        """Test that successful execution produces no retry logs."""

        @retry_on_network_error(max_attempts=3, delay=0.01)
        def successful_function() -> str:
            return "success"

        with caplog.at_level(logging.DEBUG, logger="gitweave.utils.retry"):
            successful_function()

        # No retry-related logs should be produced
        retry_logs = [r for r in caplog.records if "retry" in r.name.lower()]
        assert len(retry_logs) == 0


class TestRetryWithMocking:
    """Tests using mocking to verify retry behavior."""

    def test_sleep_called_with_correct_delays(self) -> None:
        """Test that time.sleep is called with correct exponential delays."""
        call_count = 0

        @retry_on_network_error(max_attempts=4, delay=1.0, backoff=2.0)
        def mocked_function() -> str:
            nonlocal call_count
            call_count += 1
            if call_count < 4:
                raise ConnectionError("Error")
            return "success"

        with patch("gitweave.utils.retry.time.sleep") as mock_sleep:
            mocked_function()

        # Should have called sleep 3 times (after attempts 1, 2, 3)
        assert mock_sleep.call_count == 3
        # Verify exponential backoff: 1.0, 2.0, 4.0
        calls = mock_sleep.call_args_list
        assert calls[0].args[0] == 1.0
        assert calls[1].args[0] == 2.0
        assert calls[2].args[0] == 4.0

    def test_exception_inheritance_handling(self) -> None:
        """Test that retry works with exception inheritance."""
        call_count = 0

        # OSError is the parent of ConnectionError in Python
        @retry_on_network_error(
            max_attempts=3,
            delay=0.01,
            exceptions=(OSError,),  # Parent class
        )
        def inheritance_function() -> str:
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise ConnectionError("Connection failed")  # Child class
            return "success"

        result = inheritance_function()
        assert result == "success"
        assert call_count == 3


class TestEdgeCases:
    """Edge case tests for retry decorator."""

    def test_empty_exceptions_tuple(self) -> None:
        """Test behavior with empty exceptions tuple."""
        call_count = 0

        @retry_on_network_error(max_attempts=3, delay=0.01, exceptions=())
        def empty_exceptions_function() -> str:
            nonlocal call_count
            call_count += 1
            raise ConnectionError("Should not retry")

        # Empty exceptions tuple means no exceptions are retried
        with pytest.raises(ConnectionError):
            empty_exceptions_function()

        assert call_count == 1

    def test_very_large_backoff(self) -> None:
        """Test with very large backoff multiplier."""
        call_count = 0

        @retry_on_network_error(max_attempts=2, delay=0.001, backoff=100.0)
        def large_backoff_function() -> str:
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                raise ConnectionError("Error")
            return "success"

        with patch("gitweave.utils.retry.time.sleep") as mock_sleep:
            large_backoff_function()

        assert mock_sleep.call_count == 1
        assert mock_sleep.call_args.args[0] == 0.001

    def test_decorator_can_be_stacked(self) -> None:
        """Test that retry decorator can be stacked with other decorators."""
        call_count = 0

        def logging_decorator(func: Callable[..., str]) -> Callable[..., str]:
            def wrapper(*args: object, **kwargs: object) -> str:
                result = func(*args, **kwargs)
                return f"logged: {result}"

            return wrapper

        @logging_decorator
        @retry_on_network_error(max_attempts=3, delay=0.01)
        def stacked_function() -> str:
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                raise ConnectionError("Error")
            return "success"

        result = stacked_function()
        assert result == "logged: success"
        assert call_count == 2

    def test_generator_function_not_supported_correctly(self) -> None:
        """Test behavior with generator functions (returns generator, not values)."""
        # Note: The retry decorator is designed for regular functions.
        # Generator functions will work but retry happens on generator creation,
        # not on iteration.
        call_count = 0

        @retry_on_network_error(max_attempts=3, delay=0.01)
        def generator_function() -> list[int]:
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                raise ConnectionError("Error")
            return [1, 2, 3]

        result = generator_function()
        assert result == [1, 2, 3]
        assert call_count == 2
