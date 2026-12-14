"""Unit tests for the gitweave CLI validators module.

This module tests the reusable validation utilities in gitweave.cli.validators.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from gitweave.cli.validators import (
    ValidatedRepos,
    ensure_repos_not_empty,
    print_invalid_repos_warning,
    print_no_valid_repos_error,
    validate_and_filter_repos,
)


class TestValidatedRepos:
    """Tests for the ValidatedRepos dataclass."""

    def test_empty_validated_repos(self) -> None:
        """Test creation of empty ValidatedRepos."""
        result = ValidatedRepos()

        assert result.valid_repos == []
        assert result.invalid_repos == []
        assert result.original_repos == []
        assert not result.has_valid
        assert not result.has_invalid
        assert not result.all_valid

    def test_all_valid_repos(self) -> None:
        """Test ValidatedRepos with all valid repos."""
        result = ValidatedRepos(
            valid_repos=["repo-a", "repo-b"],
            invalid_repos=[],
            original_repos=["repo-a", "repo-b"],
        )

        assert result.has_valid
        assert not result.has_invalid
        assert result.all_valid

    def test_all_invalid_repos(self) -> None:
        """Test ValidatedRepos with all invalid repos."""
        result = ValidatedRepos(
            valid_repos=[],
            invalid_repos=["missing-a", "missing-b"],
            original_repos=["missing-a", "missing-b"],
        )

        assert not result.has_valid
        assert result.has_invalid
        assert not result.all_valid

    def test_mixed_valid_invalid_repos(self) -> None:
        """Test ValidatedRepos with mix of valid and invalid repos."""
        result = ValidatedRepos(
            valid_repos=["repo-a"],
            invalid_repos=["missing-b"],
            original_repos=["repo-a", "missing-b"],
        )

        assert result.has_valid
        assert result.has_invalid
        assert not result.all_valid


class TestValidateAndFilterRepos:
    """Tests for the validate_and_filter_repos function."""

    @pytest.fixture
    def mock_context(self, tmp_path: Path) -> MagicMock:
        """Create a mock WorkspaceContext for testing."""
        ctx = MagicMock()
        ctx.console = MagicMock()

        # Set up repos_dir
        repos_dir = tmp_path / "repos"
        repos_dir.mkdir(parents=True)

        # Create a valid repo with .git directory
        valid_repo = repos_dir / "valid-repo"
        valid_repo.mkdir()
        (valid_repo / ".git").mkdir()

        # Create a directory without .git (invalid repo)
        invalid_dir = repos_dir / "invalid-dir"
        invalid_dir.mkdir()

        # Mock git_ops.repos_dir
        ctx.git_ops = MagicMock()
        ctx.git_ops.repos_dir = repos_dir

        return ctx

    def test_all_valid_repos(self, mock_context: MagicMock) -> None:
        """Test validation with all repos being valid."""
        result = validate_and_filter_repos(
            mock_context,
            ["valid-repo"],
            warn_invalid=False,
            error_if_none_valid=False,
        )

        assert result.valid_repos == ["valid-repo"]
        assert result.invalid_repos == []
        assert result.has_valid
        assert result.all_valid

    def test_all_invalid_repos(self, mock_context: MagicMock) -> None:
        """Test validation with all repos being invalid."""
        result = validate_and_filter_repos(
            mock_context,
            ["missing-repo", "invalid-dir"],
            warn_invalid=False,
            error_if_none_valid=False,
        )

        assert result.valid_repos == []
        assert set(result.invalid_repos) == {"missing-repo", "invalid-dir"}
        assert not result.has_valid

    def test_mixed_repos(self, mock_context: MagicMock) -> None:
        """Test validation with mix of valid and invalid repos."""
        result = validate_and_filter_repos(
            mock_context,
            ["valid-repo", "missing-repo"],
            warn_invalid=False,
            error_if_none_valid=False,
        )

        assert result.valid_repos == ["valid-repo"]
        assert result.invalid_repos == ["missing-repo"]
        assert result.has_valid
        assert result.has_invalid

    def test_warn_invalid_prints_warning(self, mock_context: MagicMock) -> None:
        """Test that warn_invalid=True prints warning message."""
        validate_and_filter_repos(
            mock_context,
            ["missing-repo"],
            warn_invalid=True,
            error_if_none_valid=False,
        )

        # Check that console.print was called with warning
        calls = mock_context.console.print.call_args_list
        warning_printed = any(
            "Warning" in str(call) or "not found" in str(call)
            for call in calls
        )
        assert warning_printed, "Warning message should be printed"

    def test_error_if_none_valid_prints_error(self, mock_context: MagicMock) -> None:
        """Test that error_if_none_valid=True prints error when no valid repos."""
        validate_and_filter_repos(
            mock_context,
            ["missing-repo"],
            warn_invalid=False,
            error_if_none_valid=True,
            operation_name="test operation",
        )

        # Check that console.print was called with error
        calls = mock_context.console.print.call_args_list
        error_printed = any(
            "Error" in str(call) or "test operation" in str(call)
            for call in calls
        )
        assert error_printed, "Error message should be printed"

    def test_preserves_original_repos(self, mock_context: MagicMock) -> None:
        """Test that original_repos is preserved in result."""
        original = ["valid-repo", "missing-repo", "invalid-dir"]
        result = validate_and_filter_repos(
            mock_context,
            original,
            warn_invalid=False,
            error_if_none_valid=False,
        )

        assert result.original_repos == original

    def test_empty_repos_list(self, mock_context: MagicMock) -> None:
        """Test validation with empty repos list."""
        result = validate_and_filter_repos(
            mock_context,
            [],
            warn_invalid=False,
            error_if_none_valid=False,
        )

        assert result.valid_repos == []
        assert result.invalid_repos == []
        assert not result.has_valid


class TestPrintInvalidReposWarning:
    """Tests for the print_invalid_repos_warning function."""

    def test_prints_warning_for_invalid_repos(self) -> None:
        """Test that warning is printed for invalid repos."""
        ctx = MagicMock()
        ctx.console = MagicMock()

        print_invalid_repos_warning(ctx, ["missing-a", "missing-b"])

        # Check console.print was called
        assert ctx.console.print.called
        calls = ctx.console.print.call_args_list

        # Should contain warning message
        warning_found = any("Warning" in str(call) for call in calls)
        assert warning_found

        # Should list the repos
        repos_listed = any(
            "missing-a" in str(call) or "missing-b" in str(call)
            for call in calls
        )
        assert repos_listed

    def test_no_output_for_empty_list(self) -> None:
        """Test that nothing is printed for empty invalid repos list."""
        ctx = MagicMock()
        ctx.console = MagicMock()

        print_invalid_repos_warning(ctx, [])

        ctx.console.print.assert_not_called()


class TestPrintNoValidReposError:
    """Tests for the print_no_valid_repos_error function."""

    def test_prints_error_with_operation_name(self) -> None:
        """Test that error includes operation name."""
        ctx = MagicMock()
        ctx.console = MagicMock()

        print_no_valid_repos_error(ctx, "sync")

        ctx.console.print.assert_called()
        call_args = str(ctx.console.print.call_args)
        assert "Error" in call_args
        assert "sync" in call_args

    def test_default_operation_name(self) -> None:
        """Test default operation name is used."""
        ctx = MagicMock()
        ctx.console = MagicMock()

        print_no_valid_repos_error(ctx)

        ctx.console.print.assert_called()
        call_args = str(ctx.console.print.call_args)
        assert "operate on" in call_args


class TestEnsureReposNotEmpty:
    """Tests for the ensure_repos_not_empty function."""

    def test_returns_true_for_non_empty_list(self) -> None:
        """Test that True is returned for non-empty repos list."""
        ctx = MagicMock()
        ctx.console = MagicMock()

        result = ensure_repos_not_empty(ctx, ["repo-a", "repo-b"], "all")

        assert result is True
        ctx.console.print.assert_not_called()

    def test_returns_false_for_empty_list(self) -> None:
        """Test that False is returned for empty repos list."""
        ctx = MagicMock()
        ctx.console = MagicMock()

        result = ensure_repos_not_empty(ctx, [], "all")

        assert result is False
        ctx.console.print.assert_called()

    def test_auto_mode_message(self) -> None:
        """Test message for 'auto' mode with no changes."""
        ctx = MagicMock()
        ctx.console = MagicMock()

        ensure_repos_not_empty(ctx, [], "auto")

        calls = ctx.console.print.call_args_list
        message_found = any(
            "uncommitted changes" in str(call)
            for call in calls
        )
        hint_found = any(
            "--repos=all" in str(call)
            for call in calls
        )
        assert message_found, "Should mention no uncommitted changes"
        assert hint_found, "Should provide hint about --repos=all"

    def test_custom_empty_message(self) -> None:
        """Test custom empty message."""
        ctx = MagicMock()
        ctx.console = MagicMock()

        ensure_repos_not_empty(
            ctx,
            [],
            "all",
            empty_message="Custom empty message",
        )

        calls = ctx.console.print.call_args_list
        custom_found = any(
            "Custom empty message" in str(call)
            for call in calls
        )
        assert custom_found

    def test_custom_hint_message(self) -> None:
        """Test custom hint message."""
        ctx = MagicMock()
        ctx.console = MagicMock()

        ensure_repos_not_empty(
            ctx,
            [],
            "all",
            hint_message="Custom hint message",
        )

        calls = ctx.console.print.call_args_list
        hint_found = any(
            "Custom hint message" in str(call)
            for call in calls
        )
        assert hint_found


class TestValidatedReposProperties:
    """Additional property tests for ValidatedRepos."""

    @pytest.mark.parametrize(
        "valid,invalid,expected_has_valid,expected_has_invalid,expected_all_valid",
        [
            ([], [], False, False, False),
            (["a"], [], True, False, True),
            ([], ["a"], False, True, False),
            (["a"], ["b"], True, True, False),
            (["a", "b"], [], True, False, True),
            ([], ["a", "b"], False, True, False),
            (["a", "b"], ["c"], True, True, False),
        ],
    )
    def test_property_combinations(
        self,
        valid: list[str],
        invalid: list[str],
        expected_has_valid: bool,
        expected_has_invalid: bool,
        expected_all_valid: bool,
    ) -> None:
        """Test all property combinations."""
        result = ValidatedRepos(
            valid_repos=valid,
            invalid_repos=invalid,
            original_repos=valid + invalid,
        )

        assert result.has_valid == expected_has_valid
        assert result.has_invalid == expected_has_invalid
        assert result.all_valid == expected_all_valid


class TestValidationIntegration:
    """Integration tests for validation utilities."""

    @pytest.fixture
    def workspace_with_repos(self, tmp_path: Path) -> tuple[MagicMock, list[str]]:
        """Create a mock workspace with multiple repos."""
        ctx = MagicMock()
        ctx.console = MagicMock()

        repos_dir = tmp_path / "repos"
        repos_dir.mkdir(parents=True)

        # Create valid repos
        valid_repos = ["repo-a", "repo-b", "repo-c"]
        for repo_name in valid_repos:
            repo_path = repos_dir / repo_name
            repo_path.mkdir()
            (repo_path / ".git").mkdir()

        ctx.git_ops = MagicMock()
        ctx.git_ops.repos_dir = repos_dir

        return ctx, valid_repos

    def test_validate_filters_correctly(
        self, workspace_with_repos: tuple[MagicMock, list[str]]
    ) -> None:
        """Test that validation correctly filters repos."""
        ctx, valid_repos = workspace_with_repos

        # Mix valid and invalid repos
        all_repos = valid_repos + ["missing-1", "missing-2"]

        result = validate_and_filter_repos(
            ctx,
            all_repos,
            warn_invalid=False,
            error_if_none_valid=False,
        )

        assert set(result.valid_repos) == set(valid_repos)
        assert set(result.invalid_repos) == {"missing-1", "missing-2"}

    def test_validation_order_preserved(
        self, workspace_with_repos: tuple[MagicMock, list[str]]
    ) -> None:
        """Test that validation preserves repo order."""
        ctx, valid_repos = workspace_with_repos

        result = validate_and_filter_repos(
            ctx,
            valid_repos,
            warn_invalid=False,
            error_if_none_valid=False,
        )

        # Order should be preserved
        assert result.valid_repos == valid_repos
