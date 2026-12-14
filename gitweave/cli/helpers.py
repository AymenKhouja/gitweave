"""Shared helper functions and utilities for gitweave CLI commands.

This module contains common utilities, decorators, and helper functions
used across multiple CLI commands.
"""

from __future__ import annotations

import functools
import logging
import subprocess
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Generic, TypeVar, overload

from rich.markup import escape
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from gitweave.cli.context import console, err_console
from gitweave.core.exceptions import (
    ConfigError,
    GitWeaveError,
)
from gitweave.core.types import (
    REPO_OPTION_ALL,
    REPO_OPTION_AUTO,
    PassthroughResult,
    RepoName,
    RepoOption,
)
from gitweave.git.operations import GitOperations

if TYPE_CHECKING:
    from pathlib import Path

    from rich.console import Console

    from gitweave.cli.context import WorkspaceContext

# Type variable for generic function decorator
F = TypeVar("F", bound=Callable[..., object])

# Type variable for operation result
T = TypeVar("T")

# Module logger
logger = logging.getLogger(__name__)

# Re-export for backwards compatibility
ConfigurationError = ConfigError


# =============================================================================
# Error Handling Utilities
# =============================================================================


@dataclass
class OperationResult(Generic[T]):
    """Result of a repository operation with standardized error handling.

    This class encapsulates the result of an operation that may succeed or fail,
    providing a consistent interface for handling both cases.

    Attributes:
        success: True if the operation succeeded, False otherwise.
        value: The result value if successful, None if failed.
        error: Error message if failed, None if successful.
        suggestion: Recovery suggestion if failed (from GitWeaveError).
        is_gitweave_error: True if the error was a known GitWeaveError.

    Example:
        >>> result = handle_repo_operation("my-repo", lambda: do_something())
        >>> if result.success:
        ...     print(f"Result: {result.value}")
        ... else:
        ...     print(f"Error: {result.error}")
        ...     if result.suggestion:
        ...         print(f"Suggestion: {result.suggestion}")
    """

    success: bool
    value: T | None = None
    error: str | None = None
    suggestion: str | None = None
    is_gitweave_error: bool = False

    @property
    def failed(self) -> bool:
        """True if the operation failed."""
        return not self.success


@overload
def handle_repo_operation(
    repo_name: str,
    operation: Callable[[], T],
) -> OperationResult[T]: ...


@overload
def handle_repo_operation(
    repo_name: str,
    operation: Callable[[], T],
    fallback: T,
) -> OperationResult[T]: ...


def handle_repo_operation(
    repo_name: str,
    operation: Callable[[], T],
    fallback: T | None = None,
) -> OperationResult[T]:
    """Execute a repository operation with standardized error handling.

    This function provides a consistent way to handle errors in repository
    operations. It distinguishes between known GitWeaveError exceptions (which
    have helpful messages and suggestions) and unexpected exceptions (which
    are logged with context for debugging).

    Args:
        repo_name: Name of the repository being operated on (for logging).
        operation: Callable that performs the operation and returns a result.
        fallback: Optional fallback value to use if the operation fails.

    Returns:
        OperationResult containing either the successful result or error details.

    Example:
        >>> def sync_repo():
        ...     git_ops.fetch("my-repo")
        ...     git_ops.pull("my-repo")
        ...     return "synced"
        ...
        >>> result = handle_repo_operation("my-repo", sync_repo)
        >>> if result.success:
        ...     tracker.mark_success(result.value)
        ... else:
        ...     tracker.mark_failure(result.error)

    Note:
        - GitWeaveError exceptions use their message and suggestion attributes.
        - Unexpected exceptions are logged at WARNING level with full context.
        - The repo_name is used for logging context but not for the operation.
    """
    try:
        result = operation()
        return OperationResult(success=True, value=result)
    except GitWeaveError as e:
        # Known error - use its message and suggestion
        return OperationResult(
            success=False,
            value=fallback,
            error=e.message,
            suggestion=e.suggestion,
            is_gitweave_error=True,
        )
    except Exception as e:
        # Unexpected error - log with context
        logger.debug(
            "Unexpected error in repository '%s': %s",
            repo_name,
            e,
            exc_info=True,
        )
        return OperationResult(
            success=False,
            value=fallback,
            error=f"Unexpected error: {e}",
            suggestion=None,
            is_gitweave_error=False,
        )


def execute_with_error_handling(
    repo_name: str,
    operation: Callable[[], T],
    on_success: Callable[[T], None] | None = None,
    on_gitweave_error: Callable[[str, str | None], None] | None = None,
    on_unexpected_error: Callable[[str], None] | None = None,
) -> OperationResult[T]:
    """Execute an operation with callback-based error handling.

    This is a higher-level wrapper around handle_repo_operation that allows
    specifying callbacks for different outcomes. Useful for integrating with
    progress trackers or other UI components.

    Args:
        repo_name: Name of the repository being operated on.
        operation: Callable that performs the operation.
        on_success: Called with the result value on success.
        on_gitweave_error: Called with (error_message, suggestion) on GitWeaveError.
        on_unexpected_error: Called with error message on unexpected errors.

    Returns:
        OperationResult from the operation.

    Example:
        >>> execute_with_error_handling(
        ...     "my-repo",
        ...     lambda: git_ops.pull("my-repo"),
        ...     on_success=lambda _: tracker.mark_success("Synced"),
        ...     on_gitweave_error=lambda msg, _: tracker.mark_failure(msg),
        ...     on_unexpected_error=lambda msg: tracker.mark_failure(msg),
        ... )
    """
    result = handle_repo_operation(repo_name, operation)

    if result.success:
        if on_success is not None:
            on_success(result.value)  # type: ignore[arg-type]
    elif result.is_gitweave_error:
        if on_gitweave_error is not None:
            on_gitweave_error(result.error or "Unknown error", result.suggestion)
    elif on_unexpected_error is not None:
        on_unexpected_error(result.error or "Unknown error")

    return result


def format_error_for_display(result: OperationResult[T]) -> str:
    """Format an OperationResult error for display to the user.

    Combines the error message and suggestion (if available) into a
    single formatted string suitable for display.

    Args:
        result: An OperationResult that has failed.

    Returns:
        Formatted error string, optionally including suggestion.

    Example:
        >>> result = handle_repo_operation("repo", failing_operation)
        >>> if result.failed:
        ...     tracker.mark_failure(format_error_for_display(result))
    """
    if result.success:
        return ""

    error = result.error or "Unknown error"
    if result.suggestion:
        return f"{error} (Hint: {result.suggestion})"
    return error


def display_error(error: GitWeaveError, verbose: bool = False) -> None:
    """Display a GitWeaveError with rich formatting.

    Shows the error message in red and any suggestion in yellow/dim.

    Args:
        error: The GitWeaveError to display.
        verbose: If True, show additional debug information.
    """
    # Build the error panel content
    # Message and suggestion are plain text: escape them so brackets such as
    # `gitweave[quire]` are shown, not read as Rich markup.
    error_text = f"[bold red]Error:[/bold red] {escape(error.message)}"

    if error.suggestion:
        error_text += f"\n\n[yellow]Suggestion:[/yellow] [dim]{escape(error.suggestion)}[/dim]"

    # Show additional context for verbose mode
    if verbose and error.__cause__:
        error_text += f"\n\n[dim]Caused by: {error.__cause__}[/dim]"

    # Errors go to stderr, so `gitweave ... > file` keeps only real output
    err_console.print()
    err_console.print(Panel(error_text, border_style="red", title="GitWeave Error"))
    err_console.print()


@contextmanager
def handle_gitweave_errors(verbose: bool = False) -> Iterator[None]:
    """Context manager for handling GitWeaveError exceptions.

    Catches GitWeaveError exceptions and displays them with rich formatting,
    then exits with an appropriate error code.

    Args:
        verbose: If True, show additional debug information.

    Example:
        >>> with handle_gitweave_errors():
        ...     raise WorkspaceError("Not initialized", suggestion="Run gitweave setup")
    """
    try:
        yield
    except GitWeaveError as e:
        display_error(e, verbose=verbose)
        sys.exit(1)
    except KeyboardInterrupt:
        console.print("\n[yellow]Operation cancelled.[/yellow]")
        sys.exit(130)


def gitweave_error_handler(func: F) -> F:
    """Decorator for CLI commands to handle GitWeaveError exceptions.

    Wraps a click command to catch GitWeaveError exceptions and display them
    with rich formatting. Works in conjunction with rich.traceback for
    unexpected errors:

    - GitWeaveError exceptions: Displayed with user-friendly formatting via display_error()
    - Other exceptions: Let rich.traceback handle them for developer debugging

    Args:
        func: The click command function to wrap.

    Returns:
        Wrapped function with error handling.

    Example:
        @cli.command()
        @gitweave_error_handler
        def my_command():
            raise WorkspaceError("Something failed")
    """
    import click

    @functools.wraps(func)
    def wrapper(*args: object, **kwargs: object) -> object:
        # Try to get verbose and debug flags from context
        verbose = False
        debug = False
        ctx = click.get_current_context(silent=True)
        if ctx and ctx.obj:
            if hasattr(ctx.obj, "verbose"):
                verbose = ctx.obj.verbose
            if hasattr(ctx.obj, "debug"):
                debug = ctx.obj.debug

        try:
            return func(*args, **kwargs)
        except GitWeaveError as e:
            display_error(e, verbose=verbose)
            # In debug mode, also show the traceback for GitWeaveError
            if debug and e.__traceback__:
                console.print("\n[dim]Debug traceback:[/dim]")
                console.print_exception(show_locals=True)
            sys.exit(1)
        except KeyboardInterrupt:
            console.print("\n[yellow]Operation cancelled.[/yellow]")
            sys.exit(130)
        # Let other exceptions propagate to rich.traceback handler

    return wrapper  # type: ignore[return-value]


# =============================================================================
# Default Templates
# =============================================================================


# Default registry template for new workspaces
DEFAULT_REGISTRY_TEMPLATE = """\
version: "1.0"

repos:
  example-repo:
    url: git@github.com:yourorg/example.git
    primary: true
    type: library
    depends_on: []
    test_command: pytest

suggestion_rules:
  - keywords: [example]
    repos: [example-repo]

pr_template: |
  ## Summary
  {description}

  ## Related Changes
  {related_prs}

  Generated with gitweave
"""


# =============================================================================
# Repository Resolution Helpers
# =============================================================================


def resolve_repos(ctx: WorkspaceContext, repos_option: RepoOption) -> list[RepoName]:
    """Resolve which repositories to operate on.

    This function interprets the repos_option parameter and returns a list of
    repository names to operate on. It supports three modes:

    - "auto": Returns repositories with uncommitted changes (modified repos)
    - "all": Returns all repositories configured in the workspace
    - Custom string: Parses as comma-separated list of repository names

    Args:
        ctx: Workspace context with config and git_ops.
        repos_option: One of "auto", "all", or a comma-separated list of
            repository names (e.g., "repo1,repo2,repo3").

    Returns:
        List of repository names to operate on. May be empty if no repositories
        match the criteria (e.g., "auto" with no modified repos).

    Example:
        >>> resolve_repos(ctx, "auto")  # Returns repos with uncommitted changes
        ['ml-models', 'api-service']
        >>> resolve_repos(ctx, "all")  # Returns all configured repos
        ['ml-models', 'api-service', 'core-lib']
        >>> resolve_repos(ctx, "ml-models,core-lib")  # Returns specified repos
        ['ml-models', 'core-lib']
    """
    if repos_option == REPO_OPTION_AUTO:
        # Get repos with uncommitted changes
        return ctx.git_ops.get_modified_repos()
    elif repos_option == REPO_OPTION_ALL:
        # Get all repos from config
        return ctx.config.repo_names
    else:
        # Parse comma-separated list
        return [r.strip() for r in repos_option.split(",") if r.strip()]


def get_full_diff(git_ops: GitOperations, repo_name: RepoName, staged_only: bool = False) -> str:
    """Get full git diff output for a repository.

    Runs git diff in the repository directory and returns the raw output.
    Can optionally return only staged changes.

    Args:
        git_ops: GitOperations instance providing access to repository paths.
        repo_name: Name of the repository to get diff for.
        staged_only: If True, show only staged changes (git diff --staged).
            If False, show all uncommitted changes.

    Returns:
        Full diff output as a string. Returns empty string if no changes
        or if the git command fails.
    """
    repo_path = git_ops.repos_dir / repo_name

    if staged_only:
        cmd = ["git", "diff", "--staged"]
    else:
        cmd = ["git", "diff"]

    result = subprocess.run(
        cmd,
        cwd=repo_path,
        capture_output=True,
        text=True,
    )

    return result.stdout


def validate_repos_exist(
    ctx: WorkspaceContext, repos: list[RepoName]
) -> tuple[list[RepoName], list[RepoName]]:
    """Validate that repositories exist and are valid git repos.

    Note:
        For new code, prefer using ``validate_and_filter_repos`` from
        ``gitweave.cli.validators`` which provides additional features like
        automatic console output and a richer result type.

    Checks each repository in the provided list to verify:
    1. The repository directory exists in the repos folder
    2. The directory contains a .git folder (is a valid git repository)

    Args:
        ctx: Workspace context providing access to git_ops and repository paths.
        repos: List of repository names to validate.

    Returns:
        A tuple containing two lists:
        - valid_repos: Repository names that exist and are valid git repos
        - invalid_repos: Repository names that don't exist or aren't git repos
    """
    valid_repos: list[str] = []
    invalid_repos: list[str] = []

    for repo_name in repos:
        repo_path = ctx.git_ops.repos_dir / repo_name
        if not repo_path.exists() or not (repo_path / ".git").exists():
            invalid_repos.append(repo_name)
        else:
            valid_repos.append(repo_name)

    return valid_repos, invalid_repos


# Keep underscore-prefixed names for backwards compatibility
_resolve_repos = resolve_repos
_get_full_diff = get_full_diff
_validate_repos_exist = validate_repos_exist


# =============================================================================
# Command Classification Helpers
# =============================================================================

# Frozensets of tokens that indicate destructive git commands.
# Each pattern is a frozenset of tokens that must ALL be present in the
# git_args for the command to be considered destructive.
_DESTRUCTIVE_PATTERNS: tuple[frozenset[str], ...] = (
    frozenset({"reset", "--hard"}),
    frozenset({"clean", "-f"}),
    frozenset({"clean", "-fd"}),
    frozenset({"push", "--force"}),
    frozenset({"push", "-f"}),
    frozenset({"checkout", "."}),
    frozenset({"restore", "."}),
    frozenset({"branch", "-D"}),
)

# Flags that trigger interactive mode in git.
_INTERACTIVE_FLAGS: frozenset[str] = frozenset({"-i", "--interactive", "-p", "--patch"})

# Git sub-commands that are inherently interactive.
_INTERACTIVE_COMMANDS: frozenset[str] = frozenset({"mergetool", "citool", "gui"})


def is_destructive_command(git_args: list[str]) -> bool:
    """Check whether a git command is destructive.

    Compares the provided arguments against a set of known destructive
    patterns. A command is destructive if all tokens of any pattern are
    present in the arguments.

    Args:
        git_args: The git sub-command and its arguments (e.g. ``["reset", "--hard"]``).

    Returns:
        ``True`` if the command matches any destructive pattern.

    Example:
        >>> is_destructive_command(["reset", "--hard", "HEAD~1"])
        True
        >>> is_destructive_command(["status"])
        False
    """
    arg_set = set(git_args)
    return any(pattern <= arg_set for pattern in _DESTRUCTIVE_PATTERNS)


def is_interactive_command(git_args: list[str]) -> bool:
    """Check whether a git command requires interactive terminal input.

    A command is interactive if it contains any interactive flag (``-i``,
    ``--interactive``, ``-p``, ``--patch``) or if its first argument is an
    inherently interactive git sub-command (``mergetool``, ``citool``,
    ``gui``).

    Args:
        git_args: The git sub-command and its arguments.

    Returns:
        ``True`` if the command is interactive.

    Example:
        >>> is_interactive_command(["rebase", "-i", "HEAD~3"])
        True
        >>> is_interactive_command(["mergetool"])
        True
        >>> is_interactive_command(["log", "--oneline"])
        False
    """
    if _INTERACTIVE_FLAGS.intersection(git_args):
        return True
    return bool(git_args and git_args[0] in _INTERACTIVE_COMMANDS)


# =============================================================================
# Git Pass-Through Execution
# =============================================================================


def run_git_in_repos(
    git_binary: str,
    git_args: list[str],
    repos: list[str],
    repos_dir: Path,
    console: Console,
    *,
    interactive: bool = False,
    is_tty: bool = True,
    label: bool = True,
) -> list[PassthroughResult]:
    """Run a git command across multiple repositories.

    Supports three execution modes based on the ``interactive`` and
    ``is_tty`` flags:

    1. **Non-interactive TTY** (``interactive=False``, ``is_tty=True``):
       Prints a coloured header per repo, forces ``-c color.ui=always``, captures
       output and replays it to the console.

    2. **Non-interactive pipe** (``interactive=False``, ``is_tty=False``):
       No forced colour. Stdout is written raw to ``sys.stdout``, preceded by
       a plain ``[repo_name]`` line when running in more than one repo;
       stderr lines are prefixed with ``[repo_name]``.

    3. **Interactive** (``interactive=True``): For each repo the user is
       prompted (Enter = continue, ``s`` = skip, ``q`` = quit).  The process
       inherits the terminal directly.

    Args:
        git_binary: Absolute path to the real git binary.
        git_args: Git sub-command and arguments (e.g. ``["log", "--oneline"]``).
        repos: Repository names to operate on.
        repos_dir: Parent directory containing the repository directories.
        console: Rich ``Console`` used for coloured output in TTY mode.
        interactive: Whether to run in interactive mode.
        is_tty: Whether stdout is a terminal.
        label: In pipe mode, write the ``[repo_name]`` line before each repo's
            stdout when running in more than one repo. Defaults to True.

    Returns:
        A list of :class:`PassthroughResult` instances, one per repo.
    """
    results: list[PassthroughResult] = []

    for repo_name in repos:
        repo_path = repos_dir / repo_name

        if not repo_path.is_dir():
            # In pipe mode keep stdout for git's own output
            (console if is_tty or interactive else err_console).print(
                f"[bold cyan]\\[{escape(repo_name)}][/bold cyan] "
                f"[yellow]skipped (directory not found)[/yellow]"
            )
            results.append(
                PassthroughResult(
                    repo_name=repo_name,
                    returncode=1,
                    stdout="",
                    stderr=f"Repository directory not found: {repo_path}\n",
                )
            )
            continue

        if interactive:
            result = _run_interactive(git_binary, git_args, repo_name, repo_path, console)
            if result is None:
                # User chose to quit
                break
            results.append(result)
        elif is_tty:
            results.append(_run_tty(git_binary, git_args, repo_name, repo_path, console))
        else:
            results.append(
                _run_pipe(
                    git_binary, git_args, repo_name, repo_path, label=label and len(repos) > 1
                )
            )

    return results


def _run_tty(
    git_binary: str,
    git_args: list[str],
    repo_name: str,
    repo_path: Path,
    rich_console: Console,
) -> PassthroughResult:
    """Run a git command in TTY mode with coloured output."""
    rich_console.print(f"[bold cyan]\\[{escape(repo_name)}][/bold cyan]")
    cmd = [git_binary, "-c", "color.ui=always", *git_args]
    proc = subprocess.run(
        cmd,
        cwd=repo_path,
        capture_output=True,
        text=True,
        check=False,
    )
    # Git colours its own output; write it as-is so Rich doesn't re-render it
    # (tab stops, carriage returns, brackets and :emoji: all survive).
    # stderr stays on stderr, as with plain git, so 2>/dev/null still works.
    out = rich_console.file
    if proc.stdout:
        out.write(proc.stdout)
    out.flush()
    if proc.stderr:
        sys.stderr.write(proc.stderr)
        sys.stderr.flush()
    return PassthroughResult(
        repo_name=repo_name,
        returncode=proc.returncode,
        stdout=proc.stdout,
        stderr=proc.stderr,
    )


def _run_pipe(
    git_binary: str,
    git_args: list[str],
    repo_name: str,
    repo_path: Path,
    *,
    label: bool = False,
) -> PassthroughResult:
    """Run a git command in pipe mode (no colour, prefixed stderr).

    With ``label``, a plain ``[repo_name]`` line goes before the repo's stdout,
    so output from several repos stays attributable when piped.
    """
    cmd = [git_binary, *git_args]
    proc = subprocess.run(
        cmd,
        cwd=repo_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.stdout:
        if label:
            sys.stdout.write(f"[{repo_name}]\n")
        sys.stdout.write(proc.stdout)
        sys.stdout.flush()
    if proc.stderr:
        for line in proc.stderr.splitlines(keepends=True):
            sys.stderr.write(f"[{repo_name}] {line}")
        sys.stderr.flush()
    return PassthroughResult(
        repo_name=repo_name,
        returncode=proc.returncode,
        stdout=proc.stdout,
        stderr=proc.stderr,
    )


def _run_interactive(
    git_binary: str,
    git_args: list[str],
    repo_name: str,
    repo_path: Path,
    rich_console: Console,
) -> PassthroughResult | None:
    """Run a git command interactively, prompting before each repo.

    Returns:
        A ``PassthroughResult`` if the command ran (or was skipped),
        or ``None`` if the user chose to quit.
    """
    rich_console.print(f"\n[bold cyan]\\[{repo_name}][/bold cyan]")
    try:
        answer = input("  Press Enter to run, 's' to skip, 'q' to quit: ").strip().lower()
    except EOFError:
        answer = "q"

    if answer == "q":
        return None
    if answer == "s":
        return PassthroughResult(
            repo_name=repo_name,
            returncode=0,
            stdout="",
            stderr="(skipped)",
        )

    cmd = [git_binary, *git_args]
    proc = subprocess.run(
        cmd,
        cwd=repo_path,
        stdin=sys.stdin,
        stdout=sys.stdout,
        stderr=sys.stderr,
        check=False,
    )
    return PassthroughResult(
        repo_name=repo_name,
        returncode=proc.returncode,
        stdout="",
        stderr="",
    )


# =============================================================================
# Pass-Through Summary
# =============================================================================


def print_passthrough_summary(results: list[PassthroughResult], console: Console) -> int:
    """Print a summary table when any pass-through command failed.

    If all commands succeeded the function returns ``0`` without printing
    anything.  If any command failed, a Rich table is printed and the
    function returns ``1``.

    Args:
        results: List of :class:`PassthroughResult` from ``run_git_in_repos``.
        console: Rich ``Console`` for output.

    Returns:
        ``0`` if all commands succeeded, ``1`` otherwise.
    """
    failures = [r for r in results if r.returncode != 0]
    if not failures:
        return 0

    table = Table(title="Failed Repositories", border_style="red")
    table.add_column("Repository", style="bold")
    table.add_column("Exit Code", justify="right")
    table.add_column("Stderr", overflow="fold")

    for r in failures:
        stderr_snippet = r.stderr.strip()[:200] if r.stderr else ""
        table.add_row(Text(r.repo_name), str(r.returncode), Text(stderr_snippet))

    console.print()
    console.print(table)
    return 1


__all__ = [
    "DEFAULT_REGISTRY_TEMPLATE",
    "ConfigurationError",
    "OperationResult",
    "RepoName",
    "RepoOption",
    "_get_full_diff",
    "_resolve_repos",
    "_validate_repos_exist",
    "console",
    "gitweave_error_handler",
    "display_error",
    "execute_with_error_handling",
    "format_error_for_display",
    "get_full_diff",
    "handle_gitweave_errors",
    "handle_repo_operation",
    "is_destructive_command",
    "is_interactive_command",
    "print_passthrough_summary",
    "resolve_repos",
    "run_git_in_repos",
    "validate_repos_exist",
]
