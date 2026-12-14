"""Tests for gitweave.cli.helpers error handling utilities.

This module tests the standardized error handling patterns including
handle_repo_operation, execute_with_error_handling, and OperationResult.
"""

from __future__ import annotations

import pytest

import io
from unittest.mock import MagicMock, patch

from gitweave.cli.helpers import (
    OperationResult,
    execute_with_error_handling,
    format_error_for_display,
    handle_repo_operation,
)
from gitweave.cli.progress import repo_progress
from gitweave.core.exceptions import (
    BranchNotFoundError,
    CloneError,
    GitWeaveError,
    GitError,
    GitHubError,
    RemoteOperationError,
    ValidationError,
    WorkspaceError,
)
from rich.console import Console


class TestOperationResult:
    """Tests for OperationResult dataclass."""

    def test_create_success_result(self) -> None:
        """Test creating a successful result."""
        result: OperationResult[str] = OperationResult(success=True, value="synced")

        assert result.success is True
        assert result.failed is False
        assert result.value == "synced"
        assert result.error is None
        assert result.suggestion is None
        assert result.is_gitweave_error is False

    def test_create_failure_result(self) -> None:
        """Test creating a failure result."""
        result: OperationResult[str] = OperationResult(
            success=False,
            value=None,
            error="Network timeout",
            suggestion="Check your connection",
            is_gitweave_error=True,
        )

        assert result.success is False
        assert result.failed is True
        assert result.value is None
        assert result.error == "Network timeout"
        assert result.suggestion == "Check your connection"
        assert result.is_gitweave_error is True

    def test_failure_result_with_fallback_value(self) -> None:
        """Test that failure results can have a fallback value."""
        result: OperationResult[list[str]] = OperationResult(
            success=False,
            value=[],  # Empty list as fallback
            error="Could not fetch repos",
        )

        assert result.failed
        assert result.value == []

    def test_failed_property_inverse_of_success(self) -> None:
        """Test that failed is always the inverse of success."""
        success_result: OperationResult[int] = OperationResult(success=True, value=42)
        failure_result: OperationResult[int] = OperationResult(success=False, error="error")

        assert success_result.failed is False
        assert failure_result.failed is True


class TestHandleRepoOperation:
    """Tests for handle_repo_operation function."""

    def test_successful_operation(self) -> None:
        """Test handling a successful operation."""

        def successful_op() -> str:
            return "completed"

        result = handle_repo_operation("test-repo", successful_op)

        assert result.success is True
        assert result.value == "completed"
        assert result.error is None

    def test_successful_operation_returning_none(self) -> None:
        """Test handling a successful operation that returns None."""

        def void_op() -> None:
            pass

        result = handle_repo_operation("test-repo", void_op)

        assert result.success is True
        assert result.value is None
        assert result.error is None

    def test_gitweave_error_handling(self) -> None:
        """Test handling GitWeaveError exceptions."""

        def failing_op() -> str:
            raise GitError(
                "Branch not found",
                suggestion="Create the branch first",
                repo_name="test-repo",
            )

        result = handle_repo_operation("test-repo", failing_op)

        assert result.success is False
        assert result.is_gitweave_error is True
        assert "Branch not found" in (result.error or "")
        assert result.suggestion == "Create the branch first"

    def test_workspace_error_handling(self) -> None:
        """Test handling WorkspaceError exceptions."""

        def failing_op() -> str:
            raise WorkspaceError(
                "Workspace not initialized",
                suggestion="Run gitweave setup",
            )

        result = handle_repo_operation("test-repo", failing_op)

        assert result.success is False
        assert result.is_gitweave_error is True
        assert "Workspace not initialized" in (result.error or "")
        assert "gitweave setup" in (result.suggestion or "")

    def test_github_error_handling(self) -> None:
        """Test handling GitHubError exceptions."""

        def failing_op() -> str:
            raise GitHubError(
                "API rate limit exceeded",
                suggestion="Wait and try again",
            )

        result = handle_repo_operation("test-repo", failing_op)

        assert result.success is False
        assert result.is_gitweave_error is True
        assert "rate limit" in (result.error or "").lower()

    def test_validation_error_handling(self) -> None:
        """Test handling ValidationError exceptions."""

        def failing_op() -> str:
            raise ValidationError(
                "Invalid branch name",
                field="branch_name",
            )

        result = handle_repo_operation("test-repo", failing_op)

        assert result.success is False
        assert result.is_gitweave_error is True
        assert "branch_name" in (result.error or "").lower()

    def test_clone_error_handling(self) -> None:
        """Test handling CloneError exceptions."""

        def failing_op() -> str:
            raise CloneError(
                url="git@github.com:org/repo.git",
                reason="Permission denied",
            )

        result = handle_repo_operation("test-repo", failing_op)

        assert result.success is False
        assert result.is_gitweave_error is True
        assert "Permission denied" in (result.error or "")

    def test_remote_operation_error_handling(self) -> None:
        """Test handling RemoteOperationError exceptions."""

        def failing_op() -> str:
            raise RemoteOperationError(
                operation="push",
                repo_name="test-repo",
                reason="Rejected by remote",
            )

        result = handle_repo_operation("test-repo", failing_op)

        assert result.success is False
        assert result.is_gitweave_error is True
        assert "push" in (result.error or "").lower()

    def test_branch_not_found_error_handling(self) -> None:
        """Test handling BranchNotFoundError exceptions."""

        def failing_op() -> str:
            raise BranchNotFoundError(
                repo_name="test-repo",
                branch_name="feature/new",
            )

        result = handle_repo_operation("test-repo", failing_op)

        assert result.success is False
        assert result.is_gitweave_error is True
        assert "feature/new" in (result.error or "")

    def test_unexpected_exception_handling(self) -> None:
        """Test handling unexpected exceptions."""

        def failing_op() -> str:
            raise RuntimeError("Something unexpected happened")

        result = handle_repo_operation("test-repo", failing_op)

        assert result.success is False
        assert result.is_gitweave_error is False
        assert "Unexpected error" in (result.error or "")
        assert "Something unexpected happened" in (result.error or "")

    def test_unexpected_exception_logged(self) -> None:
        """Test that unexpected exceptions are logged with context."""

        def failing_op() -> str:
            raise KeyError("missing_key")

        with patch("gitweave.cli.helpers.logger") as mock_logger:
            result = handle_repo_operation("my-repo", failing_op)

        assert result.success is False
        # debug, not warning: the result already reports the error, and a
        # warning's traceback would reach the user on stderr
        mock_logger.debug.assert_called_once()
        call_args = mock_logger.debug.call_args
        assert "my-repo" in call_args[0][1]  # repo_name in message

    def test_fallback_value_on_gitweave_error(self) -> None:
        """Test that fallback value is used on GitWeaveError."""

        def failing_op() -> list[str]:
            raise GitError("Failed", repo_name="test")

        fallback_value: list[str] = []
        result: OperationResult[list[str]] = handle_repo_operation(
            "test-repo", failing_op, fallback_value
        )

        assert result.success is False
        assert result.value == []

    def test_fallback_value_on_unexpected_error(self) -> None:
        """Test that fallback value is used on unexpected error."""

        def failing_op() -> int:
            raise TypeError("bad type")

        result = handle_repo_operation("test-repo", failing_op, fallback=-1)

        assert result.success is False
        assert result.value == -1

    def test_gitweave_error_without_suggestion(self) -> None:
        """Test handling GitWeaveError without a suggestion."""

        def failing_op() -> str:
            raise GitWeaveError("Something went wrong")

        result = handle_repo_operation("test-repo", failing_op)

        assert result.success is False
        assert result.is_gitweave_error is True
        assert result.suggestion is None


class TestExecuteWithErrorHandling:
    """Tests for execute_with_error_handling function."""

    def test_success_callback_called(self) -> None:
        """Test that success callback is called on success."""
        success_callback = MagicMock()

        def successful_op() -> str:
            return "done"

        result = execute_with_error_handling(
            "test-repo",
            successful_op,
            on_success=success_callback,
        )

        assert result.success
        success_callback.assert_called_once_with("done")

    def test_gitweave_error_callback_called(self) -> None:
        """Test that GitWeaveError callback is called on known error."""
        error_callback = MagicMock()

        def failing_op() -> str:
            raise GitError("Branch error", suggestion="Create branch first")

        result = execute_with_error_handling(
            "test-repo",
            failing_op,
            on_gitweave_error=error_callback,
        )

        assert result.failed
        error_callback.assert_called_once()
        call_args = error_callback.call_args[0]
        assert "Branch error" in call_args[0]  # error message
        assert call_args[1] == "Create branch first"  # suggestion

    def test_unexpected_error_callback_called(self) -> None:
        """Test that unexpected error callback is called on unknown error."""
        error_callback = MagicMock()

        def failing_op() -> str:
            raise ValueError("unexpected value")

        result = execute_with_error_handling(
            "test-repo",
            failing_op,
            on_unexpected_error=error_callback,
        )

        assert result.failed
        error_callback.assert_called_once()
        assert "Unexpected error" in error_callback.call_args[0][0]

    def test_no_callbacks_provided(self) -> None:
        """Test that function works without callbacks."""

        def successful_op() -> str:
            return "done"

        result = execute_with_error_handling("test-repo", successful_op)
        assert result.success

    def test_returns_operation_result(self) -> None:
        """Test that function returns OperationResult."""

        def successful_op() -> str:
            return "result"

        result = execute_with_error_handling("test-repo", successful_op)

        assert isinstance(result, OperationResult)
        assert result.value == "result"

    def test_all_callbacks_work_together(self) -> None:
        """Test that multiple callbacks can be provided."""
        success_cb = MagicMock()
        gitweave_error_cb = MagicMock()
        unexpected_error_cb = MagicMock()

        def successful_op() -> str:
            return "done"

        execute_with_error_handling(
            "test-repo",
            successful_op,
            on_success=success_cb,
            on_gitweave_error=gitweave_error_cb,
            on_unexpected_error=unexpected_error_cb,
        )

        success_cb.assert_called_once()
        gitweave_error_cb.assert_not_called()
        unexpected_error_cb.assert_not_called()


class TestFormatErrorForDisplay:
    """Tests for format_error_for_display function."""

    def test_format_error_without_suggestion(self) -> None:
        """Test formatting error without suggestion."""
        result: OperationResult[str] = OperationResult(
            success=False,
            error="Network timeout",
        )

        formatted = format_error_for_display(result)

        assert formatted == "Network timeout"

    def test_format_error_with_suggestion(self) -> None:
        """Test formatting error with suggestion."""
        result: OperationResult[str] = OperationResult(
            success=False,
            error="Branch not found",
            suggestion="Create the branch first",
        )

        formatted = format_error_for_display(result)

        assert "Branch not found" in formatted
        assert "Hint:" in formatted
        assert "Create the branch first" in formatted

    def test_format_success_returns_empty(self) -> None:
        """Test that formatting success result returns empty string."""
        result: OperationResult[str] = OperationResult(success=True, value="done")

        formatted = format_error_for_display(result)

        assert formatted == ""

    def test_format_error_none_error(self) -> None:
        """Test formatting when error is None."""
        result: OperationResult[str] = OperationResult(
            success=False,
            error=None,
        )

        formatted = format_error_for_display(result)

        assert formatted == "Unknown error"


class TestIntegrationWithProgressTracker:
    """Integration tests for error handling with progress tracker."""

    def test_handle_operation_with_progress_tracker(self) -> None:
        """Test using handle_repo_operation with progress tracker."""
        console = Console(file=io.StringIO(), force_terminal=True)
        repos = ["repo-a", "repo-b", "repo-c"]

        with repo_progress(repos, console, "Testing") as tracker:
            for repo in tracker:

                def operation() -> str:
                    if repo == "repo-a":
                        return "success"
                    elif repo == "repo-b":
                        raise GitError("Git error", repo_name=repo)
                    else:
                        raise RuntimeError("Unexpected")

                result = handle_repo_operation(repo, operation)

                if result.success:
                    tracker.mark_success(result.value or "Done")
                else:
                    tracker.mark_failure(result.error or "Unknown error")

        assert tracker.results.success_count == 1
        assert tracker.results.failure_count == 2
        assert "repo-a" in tracker.results.successes

    def test_execute_with_callbacks_and_tracker(self) -> None:
        """Test using execute_with_error_handling with tracker callbacks."""
        console = Console(file=io.StringIO(), force_terminal=True)
        repos = ["repo-a", "repo-b"]

        with repo_progress(repos, console, "Testing") as tracker:
            for repo in tracker:

                def operation() -> str:
                    if repo == "repo-a":
                        return "done"
                    else:
                        raise ValidationError("Invalid input")

                execute_with_error_handling(
                    repo,
                    operation,
                    on_success=lambda v: tracker.mark_success(v),
                    on_gitweave_error=lambda e, _: tracker.mark_failure(e),
                    on_unexpected_error=lambda e: tracker.mark_failure(e),
                )

        assert tracker.results.success_count == 1
        assert tracker.results.failure_count == 1

    def test_skip_on_specific_gitweave_error(self) -> None:
        """Test skipping on specific GitWeaveError type."""
        console = Console(file=io.StringIO(), force_terminal=True)
        repos = ["repo-a", "repo-b"]

        with repo_progress(repos, console, "Checkout") as tracker:
            for repo in tracker:

                def operation() -> str:
                    if repo == "repo-a":
                        return "checked out"
                    else:
                        raise BranchNotFoundError(repo, "feature/new")

                result = handle_repo_operation(repo, operation)

                if result.success:
                    tracker.mark_success(result.value or "Done")
                elif result.is_gitweave_error and "not found" in (result.error or "").lower():
                    tracker.mark_skipped("branch not found")
                else:
                    tracker.mark_failure(result.error or "Unknown error")

        assert tracker.results.success_count == 1
        assert tracker.results.skipped_count == 1
        assert tracker.results.failure_count == 0


class TestErrorHandlingLogging:
    """Tests for error handling logging behavior."""

    def test_gitweave_error_not_logged(self) -> None:
        """Test that GitWeaveError exceptions are not logged (they're expected)."""

        def failing_op() -> str:
            raise GitError("Expected error")

        with patch("gitweave.cli.helpers.logger") as mock_logger:
            handle_repo_operation("test-repo", failing_op)

        mock_logger.warning.assert_not_called()

    def test_unexpected_error_logged_with_exc_info(self) -> None:
        """Test that unexpected errors are logged with exc_info."""

        def failing_op() -> str:
            raise ZeroDivisionError("divide by zero")

        with patch("gitweave.cli.helpers.logger") as mock_logger:
            handle_repo_operation("test-repo", failing_op)

        mock_logger.debug.assert_called_once()
        # Check that exc_info=True was passed
        call_kwargs = mock_logger.debug.call_args[1]
        assert call_kwargs.get("exc_info") is True

    def test_unexpected_error_includes_repo_name_in_log(self) -> None:
        """Test that repo name is included in log message."""

        def failing_op() -> str:
            raise AttributeError("missing attr")

        with patch("gitweave.cli.helpers.logger") as mock_logger:
            handle_repo_operation("my-special-repo", failing_op)

        call_args = mock_logger.debug.call_args[0]
        # Format string and args
        assert "my-special-repo" in str(call_args)


class TestTypePreservation:
    """Tests for generic type preservation in OperationResult."""

    def test_int_result_type(self) -> None:
        """Test that int result type is preserved."""

        def int_op() -> int:
            return 42

        result = handle_repo_operation("repo", int_op)

        assert result.success
        assert result.value == 42
        assert isinstance(result.value, int)

    def test_list_result_type(self) -> None:
        """Test that list result type is preserved."""

        def list_op() -> list[str]:
            return ["a", "b", "c"]

        result = handle_repo_operation("repo", list_op)

        assert result.success
        assert result.value == ["a", "b", "c"]

    def test_dict_result_type(self) -> None:
        """Test that dict result type is preserved."""

        def dict_op() -> dict[str, int]:
            return {"count": 5}

        result = handle_repo_operation("repo", dict_op)

        assert result.success
        assert result.value == {"count": 5}

    def test_complex_object_result_type(self) -> None:
        """Test that complex object result type is preserved."""

        class PRInfo:
            def __init__(self, number: int, url: str) -> None:
                self.number = number
                self.url = url

        def complex_op() -> PRInfo:
            return PRInfo(123, "https://github.com/org/repo/pull/123")

        result = handle_repo_operation("repo", complex_op)

        assert result.success
        assert result.value is not None
        assert result.value.number == 123
        assert result.value.url == "https://github.com/org/repo/pull/123"


def test_display_error_shows_square_brackets_literally(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Brackets in a message or suggestion are text, not Rich markup."""
    from gitweave.cli.helpers import display_error
    from gitweave.core.exceptions import GitWeaveError

    display_error(GitWeaveError("bad [value]", suggestion="pip install 'gitweave[quire]'"))
    out = " ".join(capsys.readouterr().err.split())  # errors go to stderr
    assert "bad [value]" in out
    assert "gitweave[quire]" in out
