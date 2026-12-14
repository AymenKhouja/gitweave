"""Reusable progress bar patterns for gitweave CLI commands.

This module provides context managers and utilities for displaying progress
when iterating over repositories in CLI commands. It extracts the common
progress bar pattern used across multiple CLI commands.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import (
    TYPE_CHECKING,
    Generic,
    TypeVar,
)

from rich.markup import escape
from rich.progress import Progress, SpinnerColumn, TextColumn

if TYPE_CHECKING:
    from collections.abc import Generator, Iterator
    from types import TracebackType

    from rich.console import Console
    from rich.progress import TaskID


# Type variable for operation result
T = TypeVar("T")


class OperationStatus(Enum):
    """Status of an individual repository operation."""

    SUCCESS = auto()
    FAILURE = auto()
    SKIPPED = auto()


@dataclass(slots=True)
class RepoOperationResult(Generic[T]):
    """Result of a repository operation.

    Attributes:
        repo_name: Name of the repository.
        status: Operation status (SUCCESS, FAILURE, or SKIPPED).
        message: Optional message describing the result or error.
        data: Optional data returned from the operation.
    """

    repo_name: str
    status: OperationStatus
    message: str = ""
    data: T | None = None


@dataclass(slots=True)
class ProgressResults(Generic[T]):
    """Aggregated results from a progress operation.

    Attributes:
        successes: List of successful repo names.
        failures: List of (repo_name, error_message) tuples.
        skipped: List of (repo_name, reason) tuples.
        results: Dictionary mapping repo_name to full RepoOperationResult.
    """

    successes: list[str] = field(default_factory=list)
    failures: list[tuple[str, str]] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)
    results: dict[str, RepoOperationResult[T]] = field(default_factory=dict)

    @property
    def success_count(self) -> int:
        """Number of successful operations."""
        return len(self.successes)

    @property
    def failure_count(self) -> int:
        """Number of failed operations."""
        return len(self.failures)

    @property
    def skipped_count(self) -> int:
        """Number of skipped operations."""
        return len(self.skipped)

    @property
    def total_count(self) -> int:
        """Total number of operations."""
        return self.success_count + self.failure_count + self.skipped_count

    @property
    def all_succeeded(self) -> bool:
        """True if all operations succeeded (no failures or skips)."""
        return self.failure_count == 0 and self.skipped_count == 0

    @property
    def has_failures(self) -> bool:
        """True if there were any failures."""
        return self.failure_count > 0

    def add_success(
        self, repo_name: str, message: str = "", data: T | None = None
    ) -> None:
        """Record a successful operation.

        Args:
            repo_name: Name of the repository.
            message: Optional success message.
            data: Optional data from the operation.
        """
        self.successes.append(repo_name)
        self.results[repo_name] = RepoOperationResult(
            repo_name=repo_name,
            status=OperationStatus.SUCCESS,
            message=message,
            data=data,
        )

    def add_failure(self, repo_name: str, error: str, data: T | None = None) -> None:
        """Record a failed operation.

        Args:
            repo_name: Name of the repository.
            error: Error message describing the failure.
            data: Optional data from the operation.
        """
        self.failures.append((repo_name, error))
        self.results[repo_name] = RepoOperationResult(
            repo_name=repo_name,
            status=OperationStatus.FAILURE,
            message=error,
            data=data,
        )

    def add_skipped(self, repo_name: str, reason: str, data: T | None = None) -> None:
        """Record a skipped operation.

        Args:
            repo_name: Name of the repository.
            reason: Reason for skipping.
            data: Optional data from the operation.
        """
        self.skipped.append((repo_name, reason))
        self.results[repo_name] = RepoOperationResult(
            repo_name=repo_name,
            status=OperationStatus.SKIPPED,
            message=reason,
            data=data,
        )


class RepoProgressTracker:
    """Tracks progress for operations across multiple repositories.

    This class wraps Rich's Progress to provide a convenient interface
    for the common pattern of iterating over repos with progress display.

    Example:
        >>> with repo_progress(repos, console, "Processing") as tracker:
        ...     for repo in tracker:
        ...         try:
        ...             result = do_something(repo)
        ...             tracker.mark_success(f"Done: {result}")
        ...         except Exception as e:
        ...             tracker.mark_failure(str(e))
        >>> print(f"Succeeded: {tracker.results.success_count}")
    """

    def __init__(
        self,
        repos: list[str],
        console: Console,
        operation_name: str = "Processing",
        *,
        transient: bool = False,
    ) -> None:
        """Initialize the progress tracker.

        Args:
            repos: List of repository names to process.
            console: Rich Console for output.
            operation_name: Name of the operation for display (e.g., "Cloning").
            transient: If True, remove progress bar after completion.
        """
        self._repos = repos
        self._console = console
        self._operation_name = operation_name
        self._transient = transient

        self._progress: Progress | None = None
        self._current_task: TaskID | None = None
        self._current_repo: str | None = None
        self._results: ProgressResults[object] = ProgressResults()
        self._iterator: Iterator[str] | None = None

    @property
    def results(self) -> ProgressResults[object]:
        """Get the aggregated results."""
        return self._results

    @property
    def current_repo(self) -> str | None:
        """Get the currently processing repository name."""
        return self._current_repo

    def __enter__(self) -> RepoProgressTracker:
        """Enter the progress context."""
        self._progress = Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=self._console,
            transient=self._transient,
        )
        self._progress.__enter__()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Exit the progress context."""
        # Mark current task as failed if exception occurred
        if exc_type is not None and self._current_repo:
            error_msg = str(exc_val) if exc_val else "Unknown error"
            self._update_task_failed(error_msg)
            if self._current_repo not in self._results.results:
                self._results.add_failure(self._current_repo, error_msg)

        if self._progress:
            self._progress.__exit__(exc_type, exc_val, exc_tb)

    def __iter__(self) -> Iterator[str]:
        """Iterate over repositories with progress tracking.

        Yields:
            Repository names in order.
        """
        for repo in self._repos:
            self._current_repo = repo
            self._current_task = self._progress.add_task(  # type: ignore[union-attr]
                f"{self._operation_name} {repo}...",
                total=None,
            )
            yield repo

            # If no status was set for this repo, mark it as success
            if self._current_repo and repo not in self._results.results:
                self._results.add_success(repo)

        self._current_repo = None
        self._current_task = None

    def mark_success(self, message: str = "", *, data: object = None) -> None:
        """Mark the current repository operation as successful.

        Args:
            message: Optional message to display (e.g., "Synced").
            data: Optional data to store with the result.
        """
        if not self._current_repo:
            return

        display_msg = message or "Done"
        self._update_task_success(display_msg)
        self._results.add_success(self._current_repo, message, data)

    def mark_failure(self, error: str, *, data: object = None) -> None:
        """Mark the current repository operation as failed.

        Args:
            error: Error message describing the failure.
            data: Optional data to store with the result.
        """
        if not self._current_repo:
            return

        self._update_task_failed(error)
        self._results.add_failure(self._current_repo, error, data)

    def mark_skipped(self, reason: str, *, data: object = None) -> None:
        """Mark the current repository operation as skipped.

        Args:
            reason: Reason for skipping.
            data: Optional data to store with the result.
        """
        if not self._current_repo:
            return

        self._update_task_skipped(reason)
        self._results.add_skipped(self._current_repo, reason, data)

    def update_status(self, message: str) -> None:
        """Update the current task's status message without marking completion.

        Useful for showing intermediate progress within an operation.

        Args:
            message: New status message.
        """
        if self._progress and self._current_task is not None:
            self._progress.update(
                self._current_task,
                description=f"{self._operation_name} {self._current_repo}: {escape(message)}",
            )

    def _update_task_success(self, message: str) -> None:
        """Update task display for success."""
        if self._progress and self._current_task is not None:
            self._progress.update(
                self._current_task,
                total=1,
                completed=1,
                description=f"[green]{message}[/green] {self._current_repo}",
            )

    def _update_task_failed(self, error: str) -> None:
        """Update task display for failure."""
        if self._progress and self._current_task is not None:
            # Truncate long error messages
            max_len = 50
            truncated_error = f"{error[:max_len]}..." if len(error) > max_len else error
            self._progress.update(
                self._current_task,
                total=1,
                completed=1,
                description=f"[red]Failed[/red] {self._current_repo}: {escape(truncated_error)}",
            )

    def _update_task_skipped(self, reason: str) -> None:
        """Update task display for skipped."""
        if self._progress and self._current_task is not None:
            self._progress.update(
                self._current_task,
                total=1,
                completed=1,
                description=(
                    f"[yellow]Skipped[/yellow] {self._current_repo} [dim]({escape(reason)})[/dim]"
                ),
            )


@contextmanager
def repo_progress(
    repos: list[str],
    console: Console,
    operation_name: str = "Processing",
    *,
    transient: bool = False,
) -> Generator[RepoProgressTracker, None, None]:
    """Context manager for tracking progress over multiple repositories.

    This is the main entry point for using the progress tracking utilities.
    It creates a RepoProgressTracker that can be iterated over.

    Args:
        repos: List of repository names to process.
        console: Rich Console for output.
        operation_name: Name of the operation for display (e.g., "Cloning").
        transient: If True, remove progress bar after completion.

    Yields:
        RepoProgressTracker instance for iteration and status updates.

    Example:
        >>> from gitweave.cli.helpers import console
        >>> repos = ["ml-models", "api-service", "api-gateway"]
        >>> with repo_progress(repos, console, "Syncing") as tracker:
        ...     for repo in tracker:
        ...         try:
        ...             git_ops.pull(repo)
        ...             tracker.mark_success("Synced")
        ...         except Exception as e:
        ...             tracker.mark_failure(str(e))
        >>> if tracker.results.has_failures:
        ...     console.print(f"Failed: {tracker.results.failure_count}")
    """
    tracker = RepoProgressTracker(
        repos, console, operation_name, transient=transient
    )
    with tracker:
        yield tracker


def print_results_summary(
    results: ProgressResults[object],
    console: Console,
    *,
    success_msg: str = "Successfully processed",
    failure_msg: str = "Failed to process",
    skipped_msg: str = "Skipped",
    show_failure_details: bool = True,
    show_skipped_details: bool = False,
) -> None:
    """Print a summary of operation results.

    Args:
        results: ProgressResults to summarize.
        console: Rich Console for output.
        success_msg: Message prefix for success count.
        failure_msg: Message prefix for failure count.
        skipped_msg: Message prefix for skipped count.
        show_failure_details: If True, list individual failures.
        show_skipped_details: If True, list individual skipped items.

    Example:
        >>> print_results_summary(
        ...     tracker.results,
        ...     console,
        ...     success_msg="Successfully synced",
        ...     failure_msg="Failed to sync",
        ... )
    """
    console.print()

    if results.success_count > 0:
        console.print(
            f"[green]{success_msg} {results.success_count} "
            f"repositor{'y' if results.success_count == 1 else 'ies'}.[/green]"
        )

    if results.skipped_count > 0:
        console.print(
            f"[yellow]{skipped_msg} {results.skipped_count} "
            f"repositor{'y' if results.skipped_count == 1 else 'ies'}.[/yellow]"
        )
        if show_skipped_details:
            for repo, reason in results.skipped:
                console.print(f"  [dim]-[/dim] {repo}: {escape(reason)}")

    if results.failure_count > 0:
        console.print(
            f"[red]{failure_msg} {results.failure_count} "
            f"repositor{'y' if results.failure_count == 1 else 'ies'}:[/red]"
        )
        if show_failure_details:
            for repo, error in results.failures:
                console.print(f"  [dim]-[/dim] {repo}: {escape(error)}")


__all__ = [
    "OperationStatus",
    "ProgressResults",
    "RepoOperationResult",
    "RepoProgressTracker",
    "print_results_summary",
    "repo_progress",
]
