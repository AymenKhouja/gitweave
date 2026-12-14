"""Branch and checkout commands for gitweave CLI.

This module provides commands for managing branches across repositories.
"""

from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING

import click
from rich.markup import escape

from gitweave.cli.context import err_console, pass_context
from gitweave.cli.helpers import (
    gitweave_error_handler,
    handle_repo_operation,
    resolve_repos,
)
from gitweave.cli.progress import print_results_summary, repo_progress
from gitweave.cli.validators import (
    ensure_repos_not_empty,
    validate_and_filter_repos,
)
from gitweave.core.exceptions import BranchNotFoundError

if TYPE_CHECKING:
    from gitweave.cli.context import WorkspaceContext


@click.command()
@click.argument("branch_name")
@click.option(
    "--repos",
    default="all",
    show_default=True,
    help="Repositories to create the branch in: all, auto (only repos with "
    "uncommitted changes), or a comma-separated list.",
)
@click.option(
    "--from-branch",
    help="Base branch to create from (default: current branch).",
)
@click.option(
    "-y", "--yes",
    is_flag=True,
    help="Skip confirmation prompt.",
)
@pass_context
@gitweave_error_handler
def branch(
    ctx: WorkspaceContext,
    branch_name: str,
    repos: str,
    from_branch: str | None,
    yes: bool,
) -> None:
    """Create consistent branch across repositories.

    Creates a new branch with the same name in multiple repositories,
    ensuring consistency across your workspace.

    \b
    Examples:
        gitweave branch feature/PROJ-123-new-endpoint

        gitweave branch feature/PROJ-123 --repos=all

        gitweave branch fix/bug --repos=ml-models,api-service

        gitweave branch feature/test --from-branch=develop
    """
    ctx.initialize()

    # Refuse names git can't store as a branch before touching any repo
    valid_name = subprocess.run(
        ["git", "check-ref-format", "--branch", branch_name],
        capture_output=True, check=False, text=True,
    )
    # --branch expands shorthands like @{-1}; the name must come back as given
    if valid_name.returncode != 0 or valid_name.stdout.strip() != branch_name:
        err_console.print(
            f"[red]Error:[/red] '{escape(branch_name)}' is not a valid git branch name."
        )
        sys.exit(1)

    # Resolve target repos
    target_repos = resolve_repos(ctx, repos)

    # Check if we have repos to operate on
    if not ensure_repos_not_empty(
        ctx,
        target_repos,
        repos,
        hint_message="Use --repos=all to create branch in all repositories.",
    ):
        return

    # Validate repos exist using centralized validation
    validated = validate_and_filter_repos(
        ctx,
        target_repos,
        operation_name="create branch in",
    )

    if not validated.has_valid:
        sys.exit(1)

    valid_repos = validated.valid_repos

    # Show plan
    ctx.console.print()
    ctx.console.print(f"[bold]Creating branch:[/bold] [cyan]{escape(branch_name)}[/cyan]")
    if from_branch:
        ctx.console.print(f"[bold]From branch:[/bold] [cyan]{escape(from_branch)}[/cyan]")
    ctx.console.print("[bold]In repositories:[/bold]")
    for repo in valid_repos:
        current = ctx.git_ops.get_current_branch(repo)
        ctx.console.print(f"  [dim]-[/dim] {repo} [dim](currently on {escape(current)})[/dim]")
    ctx.console.print()

    # Confirm
    if not yes:
        if not click.confirm("Proceed?"):
            ctx.console.print("[yellow]Aborted.[/yellow]")
            return

    # Create branches using the progress helper with standardized error handling
    ctx.console.print()
    with repo_progress(valid_repos, ctx.console, "Creating branch in") as tracker:
        for repo_name in tracker:

            def create_branch_operation() -> str:
                """Create the branch in the repository."""
                ctx.git_ops.create_branch(repo_name, branch_name, from_branch)
                return "Created branch in"

            result = handle_repo_operation(repo_name, create_branch_operation)
            if result.success:
                tracker.mark_success(result.value or "Created branch in")
            else:
                tracker.mark_failure(result.error or "Unknown error")

    # Summary
    print_results_summary(
        tracker.results,
        ctx.console,
        success_msg="Successfully created branch in",
        failure_msg="Failed to create branch in",
    )
    if tracker.results.failure_count:
        sys.exit(1)


@click.command()
@click.argument("branch_name")
@click.option(
    "--repos",
    default="all",
    help="Repositories to checkout in (all or comma-separated list).",
)
@pass_context
@gitweave_error_handler
def checkout(ctx: WorkspaceContext, branch_name: str, repos: str) -> None:
    """Checkout branch across repositories.

    Switches to the specified branch in multiple repositories. If the branch
    exists on remote but not locally, it will create a local tracking branch.

    \b
    Examples:
        gitweave checkout main

        gitweave checkout develop --repos=ml-models,api-service
    """
    ctx.initialize()

    # Resolve target repos
    target_repos = resolve_repos(ctx, repos)

    # Check if we have repos to operate on
    if not ensure_repos_not_empty(ctx, target_repos, repos):
        return

    # Validate repos exist using centralized validation
    validated = validate_and_filter_repos(
        ctx,
        target_repos,
        operation_name="checkout branch in",
    )

    if not validated.has_valid:
        sys.exit(1)

    valid_repos = validated.valid_repos

    ctx.console.print(f"\n[bold]Checking out branch:[/bold] [cyan]{escape(branch_name)}[/cyan]\n")

    # Checkout branches using the progress helper with standardized error handling
    with repo_progress(valid_repos, ctx.console, "Checking out") as tracker:
        for repo_name in tracker:

            def checkout_operation() -> str | None:
                """Checkout the branch in the repository.

                Returns:
                    "Checked out" on success, None if branch not found.

                Raises:
                    BranchNotFoundError: Re-raised to indicate skip.
                """
                # Check if branch exists locally or on remote
                local_branches = ctx.git_ops.list_branches(repo_name)
                remote_branches = ctx.git_ops.list_branches(
                    repo_name, include_remote=True
                )

                has_local = branch_name in local_branches
                has_remote = any(
                    ref.endswith(f"/{branch_name}")
                    for ref in remote_branches
                    if "/" in ref
                )

                if has_local or has_remote:
                    ctx.git_ops.checkout_branch(repo_name, branch_name)
                    return "Checked out"
                else:
                    # Signal that branch was not found (handled as skip)
                    raise BranchNotFoundError(repo_name, branch_name)

            result = handle_repo_operation(repo_name, checkout_operation)
            if result.success:
                tracker.mark_success(result.value or "Checked out")
            elif result.is_gitweave_error and "not found" in (result.error or "").lower():
                # BranchNotFoundError - mark as skipped
                tracker.mark_skipped("branch not found")
            else:
                tracker.mark_failure(result.error or "Unknown error")

    # Summary
    print_results_summary(
        tracker.results,
        ctx.console,
        success_msg="Successfully checked out branch in",
        failure_msg="Failed in",
        skipped_msg="Skipped",
        show_skipped_details=True,
    )
    # A branch missing from every repo is almost always a typo
    if tracker.results.failure_count or not tracker.results.success_count:
        sys.exit(1)


__all__ = ["branch", "checkout"]
