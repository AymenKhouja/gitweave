"""Commit command for gitweave CLI.

This module provides the commit command for committing changes across repositories.
"""

from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING

import click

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
from gitweave.core.exceptions import GitError

if TYPE_CHECKING:
    from gitweave.cli.context import WorkspaceContext


@click.command()
@click.option("--message", "-m", required=True, help="Commit message.")
@click.option(
    "--repos",
    default="auto",
    help="Repositories to commit (auto, all, or comma-separated list).",
)
@click.option(
    "-a",
    "--all",
    "stage_all",
    is_flag=True,
    help="Stage all modified files (git add -A) before committing.",
)
@click.option("-y", "--yes", is_flag=True, help="Skip confirmation prompt.")
@pass_context
@gitweave_error_handler
def commit(
    ctx: WorkspaceContext,
    message: str,
    repos: str,
    stage_all: bool,
    yes: bool,
) -> None:
    """Commit changes across repositories.

    Commits changes in all repositories with modifications. By default,
    only commits already-staged changes. Use -a to stage all changes first.

    \b
    Examples:
        gitweave commit -m "Add authentication feature"

        gitweave commit -m "Fix bug" --repos=ml-models,api-service

        gitweave commit -m "Update" -a    # Stage all files first
    """
    ctx.initialize()

    # Resolve repos
    target_repos = resolve_repos(ctx, repos)

    # Check if we have repos to operate on
    if not ensure_repos_not_empty(
        ctx,
        target_repos,
        repos,
        empty_message="No repositories to commit in.",
    ):
        return

    # Validate repos exist before checking for changes
    validated = validate_and_filter_repos(
        ctx,
        target_repos,
        operation_name="commit in",
    )

    if not validated.has_valid:
        sys.exit(1)

    # Filter to only repos with changes (from validated repos only)
    repos_with_changes = [
        repo
        for repo in validated.valid_repos
        if ctx.git_ops.has_uncommitted_changes(repo)
    ]

    if not repos_with_changes:
        ctx.console.print("[yellow]No repositories with uncommitted changes.[/yellow]")
        return

    ctx.console.print(
        f"\n[bold]Will commit in {len(repos_with_changes)} "
        f"{'repository' if len(repos_with_changes) == 1 else 'repositories'}:[/bold]"
    )
    for repo in repos_with_changes:
        status = ctx.git_ops.get_status(repo)
        staged_count = len(status.staged_files)
        modified_count = len(status.modified_files)
        untracked_count = len(status.untracked_files)
        ctx.console.print(
            f"  [cyan]*[/cyan] {repo} "
            f"[dim]({staged_count} staged, {modified_count} modified, "
            f"{untracked_count} untracked)[/dim]"
        )

    ctx.console.print(f"\n[bold]Commit message:[/bold] [cyan]{message}[/cyan]")

    if stage_all:
        ctx.console.print("[dim]Will stage all changes before committing (-a flag).[/dim]")

    if not yes and not click.confirm("\nProceed with commit?"):
        ctx.console.print("[yellow]Cancelled.[/yellow]")
        return

    # Commit in each repo using the progress helper with standardized error handling
    with repo_progress(repos_with_changes, ctx.console, "Committing in") as tracker:
        for repo in tracker:

            def commit_operation() -> str:
                """Stage (if requested) and commit changes in the repository.

                Returns:
                    "Committed" on success.

                Raises:
                    GitError: If staging or commit fails (wraps subprocess errors).
                """
                repo_path = ctx.git_ops.repos_dir / repo

                try:
                    # Stage all if requested
                    if stage_all:
                        subprocess.run(
                            ["git", "add", "-A"],
                            cwd=repo_path,
                            check=True,
                            capture_output=True,
                        )

                    elif not ctx.git_ops.get_status(repo).staged_files:
                        raise GitError("nothing staged", repo_name=repo)

                    # Commit
                    subprocess.run(
                        ["git", "commit", "-m", message],
                        cwd=repo_path,
                        check=True,
                        capture_output=True,
                        text=True,
                    )
                    return "Committed"

                except subprocess.CalledProcessError as e:
                    # git prints some refusals ("nothing to commit") on stdout
                    error_msg = (e.stderr or "").strip() or (e.stdout or "").strip() or str(e)
                    # Check for "nothing to commit" which is not really an error
                    if "nothing to commit" in error_msg.lower():
                        # Signal nothing to commit (handled as skip)
                        raise GitError(
                            "nothing to commit",
                            suggestion=None,
                            repo_name=repo,
                        )
                    # Wrap other subprocess errors in GitError
                    raise GitError(
                        error_msg,
                        suggestion="Check git status and try again.",
                        repo_name=repo,
                    ) from e

            result = handle_repo_operation(repo, commit_operation)
            if result.success:
                tracker.mark_success(result.value or "Committed")
            elif result.is_gitweave_error and "nothing to commit" in (result.error or ""):
                tracker.mark_skipped("nothing to commit")
            elif result.is_gitweave_error and "nothing staged" in (result.error or ""):
                tracker.mark_skipped("nothing staged: git add the files, or use -a")
            else:
                tracker.mark_failure(result.error or "Unknown error")

    # Summary
    print_results_summary(
        tracker.results,
        ctx.console,
        success_msg="Committed in",
        failure_msg="Failed to commit in",
        skipped_msg="Skipped",
    )
    results = tracker.results
    # Like git: nothing committed anywhere is a failure, not a quiet success.
    if results.failure_count or not results.success_count:
        sys.exit(1)


__all__ = ["commit"]
