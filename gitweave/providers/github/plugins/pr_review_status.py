"""PR review-status command for GitHub provider.

This module provides the `gitweave pr review-status` command for showing
unified review status across all PRs.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

import click

from gitweave.cli.context import pass_context
from gitweave.cli.helpers import console, gitweave_error_handler
from gitweave.providers.github.plugins.shared import (
    display_review_status_table,
    get_all_pr_review_statuses,
    print_review_status_summary,
)

if TYPE_CHECKING:
    from gitweave.cli import WorkspaceContext


@click.command(name="review-status")
@click.option(
    "--repos",
    help="Comma-separated list of specific repos to check.",
)
@click.option(
    "--watch",
    "-w",
    is_flag=True,
    help="Watch mode - refresh every 30 seconds.",
)
@pass_context
@gitweave_error_handler
def review_status_command(
    ctx: WorkspaceContext,
    repos: str | None,
    watch: bool,
) -> None:
    """Show unified review status for all PRs.

    Displays a dashboard of PR review status across all repositories,
    including approval status, CI/CD check results, and merge readiness.

    Reviews column format: approved/changes/comments
    - Shows count of approvals, change requests, and comment-only reviews

    Color coding:
    - Green: Ready to merge (approved, checks passing, no conflicts)
    - Yellow: Pending (awaiting review or checks in progress)
    - Red: Blocked (changes requested, failing checks, or conflicts)

    \b
    Examples:
        gitweave pr review-status

        gitweave pr review-status --repos=ml-models,api-service

        gitweave pr review-status --watch
    """
    # Parse repos option
    target_repos: list[str] | None = None
    if repos:
        target_repos = [r.strip() for r in repos.split(",")]

    if watch:
        # Watch mode with Live display
        console.print(
            "[cyan]Watching PR review status (Ctrl+C to stop)...[/cyan]\n"
        )

        try:
            while True:
                statuses = get_all_pr_review_statuses(ctx, target_repos)

                if not statuses:
                    console.print(
                        "[yellow]No open PRs found on current branches.[/yellow]"
                    )
                    console.print(
                        "[dim]Create PRs with 'gitweave pr create' first.[/dim]"
                    )
                else:
                    # Clear screen and display table
                    console.clear()
                    console.print(
                        "[cyan]Watching PR review status "
                        "(Ctrl+C to stop)...[/cyan]\n"
                    )
                    table = display_review_status_table(statuses)
                    console.print(table)
                    print_review_status_summary(statuses)
                    console.print(
                        f"\n[dim]Last updated: {time.strftime('%H:%M:%S')} "
                        "- Refreshing in 30s[/dim]"
                    )

                time.sleep(30)

        except KeyboardInterrupt:
            console.print("\n[yellow]Watch mode stopped.[/yellow]")
    else:
        # Single fetch mode
        statuses = get_all_pr_review_statuses(ctx, target_repos)

        if not statuses:
            console.print(
                "[yellow]No open PRs found on current branches.[/yellow]"
            )
            console.print("[dim]Create PRs with 'gitweave pr create' first.[/dim]")
            return

        table = display_review_status_table(statuses)
        console.print(table)
        print_review_status_summary(statuses)


__all__ = ["plugin"]


# =============================================================================
# Plugin Registration
# =============================================================================

from gitweave.plugins.helpers import command_to_plugin

plugin = command_to_plugin(
    name="review-status",
    description="Show unified review status",
    command_factory=lambda: review_status_command,
)
