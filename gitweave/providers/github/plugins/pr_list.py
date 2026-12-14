"""PR list command for GitHub provider.

This module provides the `gitweave pr list` command for listing open PRs
across all repositories.
"""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import click
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

from gitweave.cli.context import err_console, pass_context
from gitweave.cli.helpers import console, gitweave_error_handler
from gitweave.core.exceptions import GitWeaveError

if TYPE_CHECKING:
    from gitweave.cli import WorkspaceContext
    from gitweave.providers.github.data_types import PRInfo


@click.command(name="list")
@pass_context
@gitweave_error_handler
def list_command(ctx: WorkspaceContext) -> None:
    """List open PRs across all repositories.

    Shows all open PRs for the current branch in each repository,
    making it easy to track multi-repo work in progress.

    \b
    Examples:
        gitweave pr list
    """
    console.print("[cyan]Fetching open PRs...[/cyan]\n")

    repos = ctx.config.repo_names
    pr_data: list[tuple[str, str, PRInfo]] = []
    errors: list[tuple[str, str]] = []

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        for repo in repos:
            task = progress.add_task(f"Checking {repo}...", total=None)

            try:
                # Get current branch
                branch = ctx.github_ops.get_current_branch(repo)

                if not branch:
                    progress.update(
                        task,
                        description=f"[dim]OK[/dim] {repo} [dim](no branch)[/dim]",
                    )
                    continue

                # Check for PR on this branch
                pr = ctx.github_ops.get_pr_for_branch(repo, branch)

                if pr:
                    pr_data.append((repo, branch, pr))
                    progress.update(
                        task,
                        description=(
                            f"[green]OK[/green] {repo} "
                            f"[dim](PR #{pr.number})[/dim]"
                        ),
                    )
                else:
                    progress.update(
                        task,
                        description=f"[dim]OK[/dim] {repo} [dim](no PR)[/dim]",
                    )

            except Exception as e:
                message = e.message if isinstance(e, GitWeaveError) else str(e)
                errors.append((repo, message.removeprefix(f"[{repo}] ")))
                progress.update(
                    task,
                    description=f"[red]FAIL[/red] {repo}: {e}",
                )

    console.print()

    if pr_data:
        table = Table(
            title="Open Pull Requests",
            show_header=True,
            header_style="bold",
        )
        table.add_column("Repository", style="cyan")
        table.add_column("PR #", justify="right", style="white")
        table.add_column("Title", style="white", max_width=40)
        table.add_column("Branch", style="yellow")
        table.add_column("State", style="green")

        for repo, branch, pr in pr_data:
            # Truncate long titles
            pr_title = pr.title if len(pr.title) <= 40 else pr.title[:37] + "..."
            table.add_row(repo, f"#{pr.number}", pr_title, branch, pr.state)

        console.print(table)
        console.print(f"\n[dim]Total: {len(pr_data)} open PR(s)[/dim]")
    elif not errors:
        console.print("[yellow]No open PRs found.[/yellow]")
        console.print(
            "[dim]Hint: Create PRs with 'gitweave pr create' after making "
            "changes.[/dim]"
        )

    if errors:
        # A repo that could not be checked may well have a PR: never say "none"
        noun = "repository" if len(errors) == 1 else "repositories"
        err_console.print(f"\n[red]Error:[/red] could not check {len(errors)} {noun}:")
        for repo, message in errors:
            err_console.print(f"  {repo}: {message}", markup=False, highlight=False)
        sys.exit(1)


__all__ = ["plugin"]


# =============================================================================
# Plugin Registration
# =============================================================================

from gitweave.plugins.helpers import command_to_plugin

plugin = command_to_plugin(
    name="list",
    description="List open PRs",
    command_factory=lambda: list_command,
)
