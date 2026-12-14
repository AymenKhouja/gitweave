"""Reusable validation utilities for gitweave CLI commands.

This module provides common validation patterns that can be reused across
multiple CLI commands, reducing code duplication and ensuring consistent
error messages.

Example:
    >>> from gitweave.cli.validators import validate_and_filter_repos
    >>>
    >>> validated = validate_and_filter_repos(ctx, target_repos)
    >>> if not validated.valid_repos:
    ...     ctx.console.print("[red]No valid repositories.[/red]")
    ...     return
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, TypeVar

if TYPE_CHECKING:
    from gitweave.cli import WorkspaceContext

# Type variable for generic function decorator
F = TypeVar("F", bound=Callable[..., None])


@dataclass(slots=True)
class ValidatedRepos:
    """Result of repository validation.

    This dataclass holds the results of validating a list of repository names,
    separating them into valid and invalid repositories.

    Attributes:
        valid_repos: List of repository names that exist and are valid git repos.
        invalid_repos: List of repository names that were not found or invalid.
        original_repos: The original list of repositories before validation.

    Example:
        >>> validated = validate_and_filter_repos(ctx, ["repo-a", "missing-repo"])
        >>> print(validated.valid_repos)
        ['repo-a']
        >>> print(validated.invalid_repos)
        ['missing-repo']
    """

    valid_repos: list[str] = field(default_factory=list)
    invalid_repos: list[str] = field(default_factory=list)
    original_repos: list[str] = field(default_factory=list)

    @property
    def has_invalid(self) -> bool:
        """Check if any repositories were invalid.

        Returns:
            True if there are invalid repositories, False otherwise.
        """
        return len(self.invalid_repos) > 0

    @property
    def has_valid(self) -> bool:
        """Check if any repositories were valid.

        Returns:
            True if there are valid repositories, False otherwise.
        """
        return len(self.valid_repos) > 0

    @property
    def all_valid(self) -> bool:
        """Check if all repositories were valid.

        Returns:
            True if all repositories were valid, False otherwise.
        """
        return len(self.invalid_repos) == 0 and len(self.valid_repos) > 0


def validate_and_filter_repos(
    ctx: WorkspaceContext,
    repos: list[str],
    *,
    warn_invalid: bool = True,
    error_if_none_valid: bool = True,
    operation_name: str = "operate on",
) -> ValidatedRepos:
    """Validate that repositories exist and are valid git repos.

    This function checks each repository in the provided list to ensure it
    exists on disk and contains a valid git repository (.git directory).

    Args:
        ctx: Workspace context with console and git_ops.
        repos: List of repository names to validate.
        warn_invalid: If True, print warning about invalid repos to console.
        error_if_none_valid: If True, print error when no valid repos found.
        operation_name: Name of the operation for error messages
            (e.g., "sync", "push", "create branch in").

    Returns:
        ValidatedRepos containing valid and invalid repository lists.

    Example:
        >>> validated = validate_and_filter_repos(
        ...     ctx,
        ...     ["repo-a", "missing-repo"],
        ...     operation_name="sync"
        ... )
        >>> # Prints: "Warning: The following repositories were not found..."
    """
    valid_repos: list[str] = []
    invalid_repos: list[str] = []

    for repo_name in repos:
        repo_path = ctx.git_ops.repos_dir / repo_name
        if not repo_path.exists() or not (repo_path / ".git").exists():
            invalid_repos.append(repo_name)
        else:
            valid_repos.append(repo_name)

    result = ValidatedRepos(
        valid_repos=valid_repos,
        invalid_repos=invalid_repos,
        original_repos=list(repos),
    )

    # Print warnings/errors based on options
    if warn_invalid and result.has_invalid:
        ctx.console.print(
            "[yellow]Warning: The following repositories were not found "
            "and will be skipped:[/yellow]"
        )
        for repo in result.invalid_repos:
            ctx.console.print(f"  [dim]- {repo}[/dim]")
        ctx.console.print()

    if error_if_none_valid and not result.has_valid:
        ctx.console.print(
            f"[red]Error: No valid repositories to {operation_name}.[/red]"
        )

    return result


def print_invalid_repos_warning(
    ctx: WorkspaceContext,
    invalid_repos: list[str],
) -> None:
    """Print a warning about invalid/missing repositories.

    Args:
        ctx: Workspace context with console.
        invalid_repos: List of repository names that were not found.
    """
    if not invalid_repos:
        return

    ctx.console.print(
        "[yellow]Warning: The following repositories were not found "
        "and will be skipped:[/yellow]"
    )
    for repo in invalid_repos:
        ctx.console.print(f"  [dim]- {repo}[/dim]")


def print_no_valid_repos_error(
    ctx: WorkspaceContext,
    operation_name: str = "operate on",
) -> None:
    """Print an error message when no valid repositories are found.

    Args:
        ctx: Workspace context with console.
        operation_name: Name of the operation for the error message.
    """
    ctx.console.print(
        f"[red]Error: No valid repositories to {operation_name}.[/red]"
    )


def require_valid_repos(
    repos_param: str = "repos",
    operation_name: str = "operate on",
    resolve_repos_func: Callable[[WorkspaceContext, str], list[str]] | None = None,
) -> Callable[[F], F]:
    """Decorator that validates repos exist before executing a command.

    This decorator wraps a click command function and validates that the
    specified repositories exist before running the command. If no valid
    repositories are found, it prints an appropriate message and returns
    early without executing the command.

    Args:
        repos_param: Name of the parameter containing repo list/option.
        operation_name: Name of the operation for error messages.
        resolve_repos_func: Optional function to resolve repo names from
            options like 'auto' or 'all'. If None, uses the default
            resolve_repos from helpers.

    Returns:
        Decorator function.

    Example:
        @click.command()
        @click.option("--repos", default="all")
        @pass_context
        @require_valid_repos(repos_param="repos", operation_name="sync")
        def sync(ctx: WorkspaceContext, repos: str) -> None:
            # repos will be validated before this runs
            ...
    """
    def decorator(func: F) -> F:
        @functools.wraps(func)
        def wrapper(*args: object, **kwargs: object) -> None:
            # Import here to avoid circular imports
            from gitweave.cli.helpers import resolve_repos as default_resolve

            # Get context - it could be first positional arg or in kwargs
            ctx: WorkspaceContext | None = None
            if args and hasattr(args[0], "git_ops"):
                ctx = args[0]  # type: ignore[assignment]
            elif "ctx" in kwargs:
                ctx = kwargs["ctx"]  # type: ignore[assignment]

            if ctx is None:
                # Can't validate without context, let the function handle it
                return func(*args, **kwargs)  # type: ignore[return-value]

            # Get repos value from kwargs
            repos_value = kwargs.get(repos_param, "all")
            if not isinstance(repos_value, str):
                repos_value = "all"

            # Resolve repos using provided function or default
            resolve_func = resolve_repos_func or default_resolve
            target_repos = resolve_func(ctx, repos_value)

            if not target_repos:
                if repos_value == "auto":
                    ctx.console.print(
                        "[yellow]No repositories with uncommitted changes found.[/yellow]"
                    )
                    ctx.console.print(
                        "[dim]Hint: Use --repos=all to operate on all repositories.[/dim]"
                    )
                else:
                    ctx.console.print("[yellow]No repositories specified.[/yellow]")
                return

            # Validate repos exist
            validated = validate_and_filter_repos(
                ctx,
                target_repos,
                warn_invalid=True,
                error_if_none_valid=True,
                operation_name=operation_name,
            )

            if not validated.has_valid:
                return

            # Replace the repos parameter with the comma-separated valid repos
            kwargs[repos_param] = ",".join(validated.valid_repos)

            # Also inject the validated result if the function accepts it
            if "validated_repos" in kwargs or _accepts_validated_repos(func):
                kwargs["validated_repos"] = validated

            return func(*args, **kwargs)  # type: ignore[return-value]

        return wrapper  # type: ignore[return-value]

    return decorator


def _accepts_validated_repos(func: Callable[..., object]) -> bool:
    """Check if a function accepts a validated_repos parameter.

    Args:
        func: The function to check.

    Returns:
        True if the function accepts validated_repos, False otherwise.
    """
    import inspect

    try:
        sig = inspect.signature(func)
        return "validated_repos" in sig.parameters
    except (ValueError, TypeError):
        return False


def ensure_repos_not_empty(
    ctx: WorkspaceContext,
    repos: list[str],
    repos_option: str = "all",
    empty_message: str | None = None,
    hint_message: str | None = None,
) -> bool:
    """Check that the repos list is not empty and print appropriate messages.

    This is useful for commands that need to handle the case where no
    repositories are selected (e.g., when using 'auto' mode and no repos
    have changes).

    Args:
        ctx: Workspace context with console.
        repos: List of repository names.
        repos_option: The original repos option value ('auto', 'all', etc.).
        empty_message: Custom message when no repos found. If None, uses default.
        hint_message: Custom hint message. If None, uses default for 'auto'.

    Returns:
        True if repos is not empty, False otherwise.

    Example:
        >>> if not ensure_repos_not_empty(ctx, repos, repos_option):
        ...     return
    """
    if repos:
        return True

    # Print appropriate message based on the repos option
    if empty_message:
        ctx.console.print(f"[yellow]{empty_message}[/yellow]")
    elif repos_option == "auto":
        ctx.console.print(
            "[yellow]No repositories with uncommitted changes found.[/yellow]"
        )
    else:
        ctx.console.print("[yellow]No repositories specified.[/yellow]")

    # Print hint if applicable
    if hint_message:
        ctx.console.print(f"[dim]Hint: {hint_message}[/dim]")
    elif repos_option == "auto":
        ctx.console.print(
            "[dim]Hint: Use --repos=all to operate on all repositories.[/dim]"
        )

    return False


__all__ = [
    "ValidatedRepos",
    "ensure_repos_not_empty",
    "print_invalid_repos_warning",
    "print_no_valid_repos_error",
    "require_valid_repos",
    "validate_and_filter_repos",
]
