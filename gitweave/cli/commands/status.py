"""Status and diff commands for gitweave CLI.

This module provides commands for viewing repository status and changes.
"""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import click
from rich.panel import Panel
from rich.table import Table

from gitweave.cli.context import err_console, pass_context
from gitweave.cli.helpers import (
    gitweave_error_handler,
    get_full_diff,
    validate_repos_exist,
)
from gitweave.core.exceptions import RepositoryNotFoundError

if TYPE_CHECKING:
    from gitweave.cli.context import WorkspaceContext


@click.command()
@click.option(
    "-v", "--verbose",
    is_flag=True,
    help="Show detailed status including modified files.",
)
@pass_context
@gitweave_error_handler
def status(ctx: WorkspaceContext, verbose: bool) -> None:
    """Show status of all repositories.

    Displays current branch, uncommitted changes, and ahead/behind status
    for each repository in the workspace.

    \b
    Examples:
        gitweave status

        gitweave status -v
    """
    ctx.initialize()

    config = ctx.config
    git_ops = ctx.git_ops

    if not config.repos:
        ctx.console.print("[yellow]No repositories defined in workspace.[/yellow]")
        return

    # Check which repos actually exist on disk
    repos_dir = ctx.config_manager.get_repos_path()
    if not repos_dir.exists():
        ctx.console.print("[yellow]Repos directory does not exist.[/yellow]")
        ctx.console.print("[dim]Run 'gitweave setup' to clone repositories.[/dim]")
        return

    # Build status table
    table = Table(title="Repository Status")
    table.add_column("Repository", style="cyan")
    table.add_column("Branch", style="white")
    table.add_column("Status", style="white")
    table.add_column("Ahead", justify="right", style="green")
    table.add_column("Behind", justify="right", style="red")

    modified_repos: list[str] = []
    missing_repos: list[str] = []

    for repo_name in config.repo_names:
        repo_path = repos_dir / repo_name

        if not repo_path.exists():
            missing_repos.append(repo_name)
            table.add_row(
                repo_name,
                "[dim]N/A[/dim]",
                "[yellow]not cloned[/yellow]",
                "-",
                "-",
            )
            continue

        if not (repo_path / ".git").exists():
            missing_repos.append(repo_name)
            table.add_row(
                repo_name,
                "[dim]N/A[/dim]",
                "[yellow]not a git repo[/yellow]",
                "-",
                "-",
            )
            continue

        try:
            git_status = git_ops.get_status(repo_name)

            if git_status.is_dirty:
                status_str = "[red]dirty[/red]"
                modified_repos.append(repo_name)
            else:
                status_str = "[green]clean[/green]"

            table.add_row(
                repo_name,
                git_status.current_branch,
                status_str,
                str(git_status.ahead) if git_status.ahead else "-",
                str(git_status.behind) if git_status.behind else "-",
            )

        except (RepositoryNotFoundError, Exception) as e:
            table.add_row(
                repo_name,
                "[dim]N/A[/dim]",
                f"[red]error: {e}[/red]",
                "-",
                "-",
            )

    ctx.console.print(table)

    # Summary
    ctx.console.print()
    if modified_repos:
        ctx.console.print(
            f"[yellow]Modified repositories:[/yellow] {', '.join(modified_repos)}"
        )
    if missing_repos:
        ctx.console.print(
            f"[yellow]Missing repositories:[/yellow] {', '.join(missing_repos)}"
        )
        ctx.console.print("[dim]Run 'gitweave setup' to clone missing repositories.[/dim]")

    # Verbose: show modified files
    if verbose and modified_repos:
        ctx.console.print()
        ctx.console.print("[bold]Modified files:[/bold]")

        for repo_name in modified_repos:
            try:
                git_status = git_ops.get_status(repo_name)
                ctx.console.print(f"\n  [cyan]{repo_name}:[/cyan]")

                if git_status.staged_files:
                    ctx.console.print("    [green]Staged:[/green]")
                    for f in git_status.staged_files[:5]:
                        ctx.console.print(f"      {f}")
                    if len(git_status.staged_files) > 5:
                        ctx.console.print(
                            f"      [dim]... and {len(git_status.staged_files) - 5} more[/dim]"
                        )

                if git_status.modified_files:
                    ctx.console.print("    [yellow]Modified:[/yellow]")
                    for f in git_status.modified_files[:5]:
                        ctx.console.print(f"      {f}")
                    if len(git_status.modified_files) > 5:
                        ctx.console.print(
                            f"      [dim]... and {len(git_status.modified_files) - 5} more[/dim]"
                        )

                if git_status.untracked_files:
                    ctx.console.print("    [dim]Untracked:[/dim]")
                    for f in git_status.untracked_files[:5]:
                        ctx.console.print(f"      {f}")
                    if len(git_status.untracked_files) > 5:
                        ctx.console.print(
                            f"      [dim]... and {len(git_status.untracked_files) - 5} more[/dim]"
                        )

            except Exception:
                pass


@click.command()
@click.option(
    "--repo",
    help="Specific repository (default: all modified repos).",
)
@click.option(
    "--staged",
    is_flag=True,
    help="Show only staged changes.",
)
@click.option(
    "--summary",
    is_flag=True,
    help="Show summary only (files changed count).",
)
@click.option(
    "--full",
    is_flag=True,
    help="Show full diff output.",
)
@pass_context
@gitweave_error_handler
def diff(
    ctx: WorkspaceContext,
    repo: str | None,
    staged: bool,
    summary: bool,
    full: bool,
) -> None:
    """Show changes across repositories.

    Displays a summary or full diff of changes in workspace repositories.

    \b
    Examples:
        gitweave diff                    # Summary of all modified repos

        gitweave diff --repo=ml-models  # Diff for specific repo

        gitweave diff --staged           # Only staged changes

        gitweave diff --full             # Full diff output
    """
    ctx.initialize()

    # Determine which repos to check
    if repo:
        target_repos = [repo]
    else:
        target_repos = ctx.git_ops.get_modified_repos()

        if not target_repos:
            ctx.console.print("[dim]No modified repositories found.[/dim]")
            return

    # Validate repos exist
    valid_repos, invalid_repos = validate_repos_exist(ctx, target_repos)

    if invalid_repos and repo:
        # User specified a specific repo that doesn't exist
        err_console.print(f"[red]Error:[/red] Repository '{repo}' not found.")
        sys.exit(1)

    if not valid_repos:
        ctx.console.print("[dim]No valid repositories with changes.[/dim]")
        return

    if full:
        # Show full diff output for each repo
        for repo_name in valid_repos:
            diff_output = get_full_diff(ctx.git_ops, repo_name, staged_only=staged)

            if diff_output.strip():
                title = f"Diff: {repo_name}"
                if staged:
                    title += " (staged)"
                ctx.console.print(Panel(diff_output, title=title, border_style="cyan"))
            else:
                ctx.console.print(f"[dim]{repo_name}: No changes[/dim]")
            ctx.console.print()

    elif summary:
        # Show summary table
        table = Table(title="Changes Summary")
        table.add_column("Repository", style="cyan")
        table.add_column("Files", justify="right")
        table.add_column("Insertions", justify="right", style="green")
        table.add_column("Deletions", justify="right", style="red")

        for repo_name in valid_repos:
            diff_summary = ctx.git_ops.get_diff_summary(repo_name, staged_only=staged)
            table.add_row(
                repo_name,
                str(diff_summary.files_changed),
                f"+{diff_summary.insertions}",
                f"-{diff_summary.deletions}",
            )

        ctx.console.print(table)

    else:
        # Default: Show files changed with +/- counts
        table = Table(title="Modified Files")
        table.add_column("Repository", style="cyan")
        table.add_column("File", style="white")
        table.add_column("Changes", justify="right")

        for repo_name in valid_repos:
            diff_summary = ctx.git_ops.get_diff_summary(repo_name, staged_only=staged)
            # git diff leaves out new files; status counts them, so list them too
            untracked = [] if staged else ctx.git_ops.get_repo(repo_name).untracked_files

            if diff_summary.files:
                for i, file_path in enumerate(diff_summary.files):
                    # Show repo name only on first row
                    repo_display = repo_name if i == 0 else ""
                    table.add_row(
                        repo_display,
                        file_path,
                        f"[green]+{diff_summary.insertions}[/green]/[red]-{diff_summary.deletions}[/red]"
                        if i == 0
                        else "",
                    )
            for i, file_path in enumerate(untracked):
                repo_display = repo_name if i == 0 and not diff_summary.files else ""
                table.add_row(repo_display, file_path, "[yellow]new, untracked[/yellow]")
            if not diff_summary.files and not untracked:
                table.add_row(repo_name, "[dim]No changes[/dim]", "")

        ctx.console.print(table)

        # Show totals
        total_files = sum(
            ctx.git_ops.get_diff_summary(r, staged_only=staged).files_changed
            for r in valid_repos
        )
        total_insertions = sum(
            ctx.git_ops.get_diff_summary(r, staged_only=staged).insertions
            for r in valid_repos
        )
        total_deletions = sum(
            ctx.git_ops.get_diff_summary(r, staged_only=staged).deletions
            for r in valid_repos
        )

        ctx.console.print()
        ctx.console.print(
            f"[bold]Total:[/bold] {total_files} {'file' if total_files == 1 else 'files'}, "
            f"[green]+{total_insertions}[/green] "
            f"{'insertion' if total_insertions == 1 else 'insertions'}, "
            f"[red]-{total_deletions}[/red] {'deletion' if total_deletions == 1 else 'deletions'}"
        )


__all__ = ["diff", "status"]
