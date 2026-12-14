"""Tests for gitweave.cli.progress module.

This module tests the reusable progress bar patterns used across CLI commands.
"""

from __future__ import annotations

import io

import pytest
from gitweave.cli.progress import (
    OperationStatus,
    ProgressResults,
    RepoOperationResult,
    RepoProgressTracker,
    print_results_summary,
    repo_progress,
)
from rich.console import Console


class TestOperationStatus:
    """Tests for OperationStatus enum."""

    def test_status_values_exist(self) -> None:
        """Test that expected status values exist."""
        assert OperationStatus.SUCCESS is not None
        assert OperationStatus.FAILURE is not None
        assert OperationStatus.SKIPPED is not None

    def test_status_values_unique(self) -> None:
        """Test that status values are unique."""
        statuses = [OperationStatus.SUCCESS, OperationStatus.FAILURE, OperationStatus.SKIPPED]
        assert len(statuses) == len(set(statuses))


class TestRepoOperationResult:
    """Tests for RepoOperationResult dataclass."""

    def test_create_success_result(self) -> None:
        """Test creating a successful operation result."""
        result = RepoOperationResult(
            repo_name="test-repo",
            status=OperationStatus.SUCCESS,
            message="completed",
        )
        assert result.repo_name == "test-repo"
        assert result.status == OperationStatus.SUCCESS
        assert result.message == "completed"
        assert result.data is None

    def test_create_failure_result_with_data(self) -> None:
        """Test creating a failure result with associated data."""
        error_data = {"code": 500, "details": "connection timeout"}
        result = RepoOperationResult(
            repo_name="api-hub",
            status=OperationStatus.FAILURE,
            message="network error",
            data=error_data,
        )
        assert result.repo_name == "api-hub"
        assert result.status == OperationStatus.FAILURE
        assert result.message == "network error"
        assert result.data == error_data

    def test_create_skipped_result(self) -> None:
        """Test creating a skipped operation result."""
        result = RepoOperationResult(
            repo_name="ml-models",
            status=OperationStatus.SKIPPED,
            message="branch not found",
        )
        assert result.status == OperationStatus.SKIPPED


class TestProgressResults:
    """Tests for ProgressResults dataclass."""

    def test_empty_results(self) -> None:
        """Test initial state of empty results."""
        results: ProgressResults[str] = ProgressResults()
        assert results.success_count == 0
        assert results.failure_count == 0
        assert results.skipped_count == 0
        assert results.total_count == 0
        assert results.all_succeeded is True
        assert results.has_failures is False

    def test_add_success(self) -> None:
        """Test adding successful results."""
        results: ProgressResults[str] = ProgressResults()
        results.add_success("repo-a", "synced", data="commit-abc123")
        results.add_success("repo-b", "synced")

        assert results.success_count == 2
        assert results.total_count == 2
        assert results.all_succeeded is True
        assert "repo-a" in results.successes
        assert "repo-b" in results.successes
        assert results.results["repo-a"].data == "commit-abc123"

    def test_add_failure(self) -> None:
        """Test adding failure results."""
        results: ProgressResults[str] = ProgressResults()
        results.add_failure("repo-a", "network error")
        results.add_failure("repo-b", "permission denied")

        assert results.failure_count == 2
        assert results.total_count == 2
        assert results.all_succeeded is False
        assert results.has_failures is True
        assert ("repo-a", "network error") in results.failures
        assert ("repo-b", "permission denied") in results.failures

    def test_add_skipped(self) -> None:
        """Test adding skipped results."""
        results: ProgressResults[str] = ProgressResults()
        results.add_skipped("repo-a", "already up to date")
        results.add_skipped("repo-b", "branch not found")

        assert results.skipped_count == 2
        assert results.total_count == 2
        assert results.all_succeeded is False  # Skipped also means not all succeeded
        assert results.has_failures is False
        assert ("repo-a", "already up to date") in results.skipped

    def test_mixed_results(self) -> None:
        """Test with mixed success, failure, and skipped results."""
        results: ProgressResults[str] = ProgressResults()
        results.add_success("repo-a", "done")
        results.add_failure("repo-b", "error")
        results.add_skipped("repo-c", "skipped")

        assert results.success_count == 1
        assert results.failure_count == 1
        assert results.skipped_count == 1
        assert results.total_count == 3
        assert results.all_succeeded is False
        assert results.has_failures is True

    def test_results_dict_populated(self) -> None:
        """Test that results dict is populated with RepoOperationResult objects."""
        results: ProgressResults[str] = ProgressResults()
        results.add_success("repo-a", "synced")
        results.add_failure("repo-b", "failed")

        assert "repo-a" in results.results
        assert "repo-b" in results.results
        assert results.results["repo-a"].status == OperationStatus.SUCCESS
        assert results.results["repo-b"].status == OperationStatus.FAILURE


class TestRepoProgressTracker:
    """Tests for RepoProgressTracker class."""

    def test_iteration_over_repos(self) -> None:
        """Test iterating over repositories."""
        console = Console(file=io.StringIO(), force_terminal=True)
        repos = ["repo-a", "repo-b", "repo-c"]

        with RepoProgressTracker(repos, console, "Processing") as tracker:
            visited_repos = []
            for repo in tracker:
                visited_repos.append(repo)
                tracker.mark_success("Done")

        assert visited_repos == repos
        assert tracker.results.success_count == 3

    def test_mark_success(self) -> None:
        """Test marking operations as successful."""
        console = Console(file=io.StringIO(), force_terminal=True)
        repos = ["repo-a"]

        with RepoProgressTracker(repos, console, "Testing") as tracker:
            for repo in tracker:
                tracker.mark_success("Completed")

        assert tracker.results.success_count == 1
        assert tracker.results.failure_count == 0

    def test_mark_failure(self) -> None:
        """Test marking operations as failed."""
        console = Console(file=io.StringIO(), force_terminal=True)
        repos = ["repo-a"]

        with RepoProgressTracker(repos, console, "Testing") as tracker:
            for repo in tracker:
                tracker.mark_failure("Connection timeout")

        assert tracker.results.failure_count == 1
        assert tracker.results.success_count == 0
        assert ("repo-a", "Connection timeout") in tracker.results.failures

    def test_mark_skipped(self) -> None:
        """Test marking operations as skipped."""
        console = Console(file=io.StringIO(), force_terminal=True)
        repos = ["repo-a"]

        with RepoProgressTracker(repos, console, "Testing") as tracker:
            for repo in tracker:
                tracker.mark_skipped("Branch not found")

        assert tracker.results.skipped_count == 1
        assert ("repo-a", "Branch not found") in tracker.results.skipped

    def test_auto_success_when_no_status_set(self) -> None:
        """Test that repos without explicit status are marked as success."""
        console = Console(file=io.StringIO(), force_terminal=True)
        repos = ["repo-a", "repo-b"]

        with RepoProgressTracker(repos, console, "Testing") as tracker:
            for repo in tracker:
                # Don't call mark_success, mark_failure, or mark_skipped
                pass

        # All repos should be automatically marked as success
        assert tracker.results.success_count == 2

    def test_current_repo_property(self) -> None:
        """Test current_repo property during iteration."""
        console = Console(file=io.StringIO(), force_terminal=True)
        repos = ["repo-a", "repo-b"]

        with RepoProgressTracker(repos, console, "Testing") as tracker:
            current_repos = []
            for _ in tracker:
                current_repos.append(tracker.current_repo)
                tracker.mark_success()

        assert current_repos == repos
        # After iteration, current_repo should be None
        assert tracker.current_repo is None

    def test_exception_marks_failure(self) -> None:
        """Test that exceptions during iteration mark the current repo as failed."""
        console = Console(file=io.StringIO(), force_terminal=True)
        repos = ["repo-a", "repo-b"]

        with pytest.raises(ValueError, match="test error"):
            with RepoProgressTracker(repos, console, "Testing") as tracker:
                for repo in tracker:
                    if repo == "repo-b":
                        raise ValueError("test error")
                    tracker.mark_success()

        # repo-a should be success, repo-b should be failure
        assert "repo-a" in tracker.results.successes
        assert tracker.results.failure_count == 1

    def test_update_status_intermediate(self) -> None:
        """Test updating status message during operation."""
        console = Console(file=io.StringIO(), force_terminal=True)
        repos = ["repo-a"]

        with RepoProgressTracker(repos, console, "Processing") as tracker:
            for _ in tracker:
                tracker.update_status("Step 1 of 3")
                tracker.update_status("Step 2 of 3")
                tracker.mark_success("Done")

        assert tracker.results.success_count == 1


class TestRepoProgressContextManager:
    """Tests for repo_progress context manager function."""

    def test_basic_usage(self) -> None:
        """Test basic context manager usage."""
        console = Console(file=io.StringIO(), force_terminal=True)
        repos = ["repo-a", "repo-b"]

        with repo_progress(repos, console, "Syncing") as tracker:
            for repo in tracker:
                tracker.mark_success("Synced")

        assert tracker.results.success_count == 2

    def test_mixed_results_usage(self) -> None:
        """Test context manager with mixed results."""
        console = Console(file=io.StringIO(), force_terminal=True)
        repos = ["repo-a", "repo-b", "repo-c"]

        with repo_progress(repos, console, "Processing") as tracker:
            for repo in tracker:
                if repo == "repo-a":
                    tracker.mark_success("Done")
                elif repo == "repo-b":
                    tracker.mark_failure("Network error")
                else:
                    tracker.mark_skipped("Already done")

        assert tracker.results.success_count == 1
        assert tracker.results.failure_count == 1
        assert tracker.results.skipped_count == 1

    def test_transient_option(self) -> None:
        """Test that transient option is passed through."""
        console = Console(file=io.StringIO(), force_terminal=True)
        repos = ["repo-a"]

        with repo_progress(repos, console, "Testing", transient=True) as tracker:
            for _ in tracker:
                tracker.mark_success()

        assert tracker.results.success_count == 1

    def test_empty_repos_list(self) -> None:
        """Test handling of empty repository list."""
        console = Console(file=io.StringIO(), force_terminal=True)
        repos: list[str] = []

        with repo_progress(repos, console, "Processing") as tracker:
            for _ in tracker:
                pass  # Should not iterate

        assert tracker.results.total_count == 0


class TestPrintResultsSummary:
    """Tests for print_results_summary function."""

    def test_print_success_only(self) -> None:
        """Test printing summary with only successes."""
        output = io.StringIO()
        console = Console(file=output, force_terminal=False, no_color=True)

        results: ProgressResults[str] = ProgressResults()
        results.add_success("repo-a")
        results.add_success("repo-b")

        print_results_summary(results, console, success_msg="Successfully synced")

        output_text = output.getvalue()
        assert "Successfully synced 2 repositories" in output_text

    def test_print_failures_only(self) -> None:
        """Test printing summary with only failures."""
        output = io.StringIO()
        console = Console(file=output, force_terminal=False, no_color=True)

        results: ProgressResults[str] = ProgressResults()
        results.add_failure("repo-a", "error 1")
        results.add_failure("repo-b", "error 2")

        print_results_summary(results, console, failure_msg="Failed to sync")

        output_text = output.getvalue()
        assert "Failed to sync 2 repositories" in output_text
        assert "error 1" in output_text
        assert "error 2" in output_text

    def test_failure_text_in_brackets_is_shown_literally(self) -> None:
        """Git messages like "[rejected]" must not be eaten as Rich markup."""
        output = io.StringIO()
        console = Console(file=output, force_terminal=False, no_color=True)

        results: ProgressResults[str] = ProgressResults()
        results.add_failure("repo-a", "[rejected] (fetch first)")

        print_results_summary(results, console, failure_msg="Failed to push")

        assert "[rejected] (fetch first)" in output.getvalue()

    def test_print_mixed_results(self) -> None:
        """Test printing summary with mixed results."""
        output = io.StringIO()
        console = Console(file=output, force_terminal=False, no_color=True)

        results: ProgressResults[str] = ProgressResults()
        results.add_success("repo-a")
        results.add_failure("repo-b", "error")
        results.add_skipped("repo-c", "already done")

        print_results_summary(
            results,
            console,
            success_msg="Synced",
            failure_msg="Failed",
            skipped_msg="Skipped",
        )

        output_text = output.getvalue()
        assert "Synced 1 repository" in output_text
        assert "Skipped 1 repository" in output_text
        assert "Failed 1 repository" in output_text

    def test_print_skipped_details(self) -> None:
        """Test printing skipped details when enabled."""
        output = io.StringIO()
        console = Console(file=output, force_terminal=False, no_color=True)

        results: ProgressResults[str] = ProgressResults()
        results.add_skipped("repo-a", "branch not found")

        print_results_summary(
            results,
            console,
            show_skipped_details=True,
        )

        output_text = output.getvalue()
        assert "branch not found" in output_text

    def test_print_no_failure_details(self) -> None:
        """Test not printing failure details when disabled."""
        output = io.StringIO()
        console = Console(file=output, force_terminal=False, no_color=True)

        results: ProgressResults[str] = ProgressResults()
        results.add_failure("repo-a", "secret error details")

        print_results_summary(
            results,
            console,
            show_failure_details=False,
        )

        output_text = output.getvalue()
        assert "secret error details" not in output_text

    def test_singular_vs_plural(self) -> None:
        """Test correct singular/plural grammar."""
        output = io.StringIO()
        console = Console(file=output, force_terminal=False, no_color=True)

        results: ProgressResults[str] = ProgressResults()
        results.add_success("repo-a")

        print_results_summary(results, console)

        output_text = output.getvalue()
        # Should use singular "repository" for 1 item
        assert "1 repository" in output_text
        assert "1 repositories" not in output_text


class TestIntegration:
    """Integration tests for progress utilities."""

    def test_typical_cli_workflow(self) -> None:
        """Test a typical CLI command workflow using progress utilities."""
        console = Console(file=io.StringIO(), force_terminal=True)
        repos = ["ml-models", "api-service", "api-gateway"]

        # Simulate a sync operation
        with repo_progress(repos, console, "Syncing") as tracker:
            for repo in tracker:
                if repo == "ml-models":
                    # Successful sync
                    tracker.mark_success("Synced")
                elif repo == "api-service":
                    # Failed sync
                    tracker.mark_failure("Remote not responding")
                else:
                    # Skipped (dirty repo)
                    tracker.mark_skipped("uncommitted changes")

        # Verify results
        assert tracker.results.success_count == 1
        assert tracker.results.failure_count == 1
        assert tracker.results.skipped_count == 1
        assert "ml-models" in tracker.results.successes
        assert tracker.results.results["api-service"].status == OperationStatus.FAILURE

    def test_data_storage_in_results(self) -> None:
        """Test storing custom data with results."""
        console = Console(file=io.StringIO(), force_terminal=True)
        repos = ["repo-a"]

        pr_info = {"number": 123, "url": "https://github.com/org/repo/pull/123"}

        with repo_progress(repos, console, "Creating PR") as tracker:
            for _ in tracker:
                tracker.mark_success("Created", data=pr_info)

        # Retrieve the stored data
        result = tracker.results.results["repo-a"]
        assert result.data == pr_info
