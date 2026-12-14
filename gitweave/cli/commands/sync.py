"""Sync, pull, and push commands for gitweave CLI.

This module provides commands for synchronizing repositories with remotes.
"""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import click

from gitweave.cli.commands.wiki import refresh_wiki_after_sync
from gitweave.cli.context import pass_context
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

if TYPE_CHECKING:
    from gitweave.cli.context import WorkspaceContext


@click.command()
@click.option(
    "--repos",
    default="all",
    help="Repositories to sync (all or comma-separated list).",
)
@click.option(
    "--remote",
    default="origin",
    help="Remote to sync from (default: origin).",
)
@click.option(
    "-y", "--yes",
    is_flag=True,
    help="Skip confirmation prompts.",
)
@click.option(
    "--no-wiki",
    is_flag=True,
    help="Don't refresh the quire wiki (.workspace/wiki) after syncing.",
)
@pass_context
@gitweave_error_handler
def sync(
    ctx: WorkspaceContext,
    repos: str,
    remote: str,
    yes: bool,
    no_wiki: bool,
) -> None:
    """Sync repositories with remote (pull latest changes).

    Pulls latest changes from the remote for all or specified repositories.
    Skips repositories with uncommitted changes unless confirmed.

    \b
    Examples:
        gitweave sync

        gitweave sync --repos=ml-models,api-service

        gitweave sync --remote=upstream
    """
    ctx.initialize()

    # Resolve which repos to sync
    target_repos = resolve_repos(ctx, repos)

    # Check if we have repos to operate on
    if not ensure_repos_not_empty(
        ctx,
        target_repos,
        repos,
        empty_message="No repositories to sync.",
    ):
        return

    # Validate repos exist using centralized validation
    validated = validate_and_filter_repos(
        ctx,
        target_repos,
        operation_name="sync",
    )

    if not validated.has_valid:
        sys.exit(1)

    valid_repos = validated.valid_repos

    # Check for dirty repos
    dirty_repos: list[str] = []
    clean_repos: list[str] = []

    for repo_name in valid_repos:
        try:
            if ctx.git_ops.has_uncommitted_changes(repo_name):
                dirty_repos.append(repo_name)
            else:
                clean_repos.append(repo_name)
        except Exception:
            dirty_repos.append(repo_name)

    if dirty_repos:
        ctx.console.print(
            "[yellow]Warning: The following repositories have uncommitted changes:[/yellow]"
        )
        for repo in dirty_repos:
            ctx.console.print(f"  [dim]- {repo}[/dim]")
        ctx.console.print()

        if not yes:
            ctx.console.print("These repositories will be skipped to avoid conflicts.")
            if not click.confirm("Continue with clean repositories only?"):
                ctx.console.print("[yellow]Aborted.[/yellow]")
                return
        else:
            ctx.console.print("[dim]Skipping dirty repositories (--yes mode).[/dim]")

        ctx.console.print()
        repos_to_sync = clean_repos
    else:
        repos_to_sync = valid_repos

    if not repos_to_sync:
        ctx.console.print("[yellow]No clean repositories to sync.[/yellow]")
        ctx.console.print("[dim]Commit or stash your changes first.[/dim]")
        return

    ctx.console.print(
        f"[bold]Syncing {len(repos_to_sync)} repositories from '{remote}':[/bold]\n"
    )

    # Sync repositories using the progress helper with standardized error handling.
    # A branch with nothing to pull from (never pushed, upstream deleted) is
    # skipped with its reason, not retried into a failure.
    skip_reasons: dict[str, str] = {}
    with repo_progress(repos_to_sync, ctx.console, "Pulling") as tracker:
        for repo_name in tracker:

            def sync_operation() -> str:
                """Fetch and pull the repository, unless there is nothing to pull from."""
                # --prune drops the remote-tracking ref of a branch deleted on
                # the remote (a merged PR), so the check below sees it as gone.
                ctx.git_ops.fetch(repo_name, remote, prune=True)
                if reason := ctx.git_ops.pull_skip_reason(repo_name):
                    skip_reasons[repo_name] = reason
                    return "Skipped"
                ctx.git_ops.pull(repo_name, remote)
                return "Synced"

            result = handle_repo_operation(repo_name, sync_operation)
            if not result.success:
                tracker.mark_failure(result.error or "Unknown error")
            elif repo_name in skip_reasons:
                tracker.mark_skipped(skip_reasons[repo_name])
            else:
                tracker.mark_success(result.value or "Synced")

    # Summary
    print_results_summary(
        tracker.results,
        ctx.console,
        success_msg="Successfully synced",
        failure_msg="Failed to sync",
        skipped_msg="Nothing to pull in",
        show_skipped_details=True,
    )
    if dirty_repos:
        ctx.console.print(
            f"[yellow]Skipped {len(dirty_repos)} repositories with uncommitted changes.[/yellow]"
        )
    if tracker.results.failure_count:
        sys.exit(1)

    if not no_wiki and (warning := refresh_wiki_after_sync(ctx)):
        ctx.console.print(warning, style="yellow", markup=False)


@click.command()
@click.option(
    "--repos",
    default="auto",
    help="Repositories to push (auto, all, or comma-separated list).",
)
@click.option(
    "--remote",
    default="origin",
    help="Remote to push to (default: origin).",
)
@click.option(
    "-u",
    "--set-upstream",
    is_flag=True,
    help="Set upstream tracking branch.",
)
@click.option("-y", "--yes", is_flag=True, help="Skip confirmation prompt.")
@pass_context
@gitweave_error_handler
def push(
    ctx: WorkspaceContext,
    repos: str,
    remote: str,
    set_upstream: bool,
    yes: bool,
) -> None:
    """Push branches to remote.

    Pushes current branches to the remote repository. Use -u to set
    upstream tracking for new branches.

    \b
    Examples:
        gitweave push

        gitweave push -u    # Set upstream tracking

        gitweave push --repos=ml-models,api-service

        gitweave push --remote=upstream
    """
    ctx.initialize()

    # Resolve repos. By default push what has been committed but not pushed,
    # since after `commit` nothing is left uncommitted.
    if repos == "auto":
        target_repos = ctx.git_ops.get_unpushed_repos(remote=remote)
    else:
        target_repos = resolve_repos(ctx, repos)

    # Check if we have repos to operate on
    if not ensure_repos_not_empty(
        ctx,
        target_repos,
        repos,
        empty_message="No repositories selected.",
    ):
        return

    # Validate repos exist using centralized validation
    validated = validate_and_filter_repos(
        ctx,
        target_repos,
        operation_name="push",
    )

    if not validated.has_valid:
        sys.exit(1)

    valid_repos = validated.valid_repos

    ctx.console.print(
        f"\n[bold]Will push {len(valid_repos)} repositories to [cyan]{remote}[/cyan]:[/bold]"
    )
    for repo in valid_repos:
        try:
            branch = ctx.git_ops.get_current_branch(repo)
            ctx.console.print(f"  [cyan]*[/cyan] {repo} [dim](branch: {branch})[/dim]")
        except Exception as e:
            ctx.console.print(f"  [cyan]*[/cyan] {repo} [red](error: {e})[/red]")

    if set_upstream:
        ctx.console.print("\n[dim]Will set upstream tracking branch (-u flag).[/dim]")

    if not yes and not click.confirm("\nProceed with push?"):
        ctx.console.print("[yellow]Cancelled.[/yellow]")
        return

    # Push each repo using the progress helper with standardized error handling
    with repo_progress(valid_repos, ctx.console, "Pushing") as tracker:
        for repo in tracker:

            def push_operation() -> str:
                """Push the repository to remote."""
                ctx.git_ops.push(repo, remote=remote, set_upstream=set_upstream)
                return "Pushed"

            result = handle_repo_operation(repo, push_operation)
            if result.success:
                tracker.mark_success(result.value or "Pushed")
            else:
                tracker.mark_failure(result.error or "Unknown error")

    # Summary
    print_results_summary(
        tracker.results,
        ctx.console,
        success_msg="Pushed",
        failure_msg="Failed to push",
    )
    if tracker.results.failure_count:
        sys.exit(1)


__all__ = ["push", "sync"]
