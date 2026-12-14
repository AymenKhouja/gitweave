"""PR checks command for GitHub provider.

This module provides the `gitweave pr checks` command for showing CI/CD
check status across all PRs.
"""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import click
from rich.markup import escape

from gitweave.cli.context import pass_context
from gitweave.cli.helpers import console, gitweave_error_handler
from gitweave.plugins.helpers import command_to_plugin
from gitweave.providers.github.plugins.shared import (
    display_checks_status,
    get_all_pr_checks,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from gitweave.cli import WorkspaceContext
    from gitweave.providers.base import CheckRunProtocol


@click.command(name="checks")
@click.option(
    "--repos",
    help="Comma-separated list of specific repos to check.",
)
@click.option(
    "--verbose",
    "-v",
    is_flag=True,
    help="Show individual check details.",
)
@click.option(
    "--failed-only",
    "-f",
    is_flag=True,
    help="Show only failing checks.",
)
@pass_context
@gitweave_error_handler
def checks_command(
    ctx: WorkspaceContext,
    repos: str | None,
    verbose: bool,
    failed_only: bool,
) -> None:
    """Show CI/CD check status for all PRs.

    Displays aggregated CI/CD check status across all repositories
    with PRs on current branches.

    Status indicators:
    - OK: Check passed (SUCCESS, NEUTRAL, SKIPPED)
    - FAIL: Check failed (FAILURE, CANCELLED, TIMED_OUT, etc.)
    - ...: Check in progress or queued

    \b
    Examples:
        gitweave pr checks

        gitweave pr checks --verbose

        gitweave pr checks --failed-only

        gitweave pr checks --repos=ml-models,api-service -v
    """
    # Parse repos option
    target_repos: list[str] | None = None
    if repos:
        target_repos = [r.strip() for r in repos.split(",")]

    report = get_all_pr_checks(ctx, target_repos)
    checks_by_repo = report.checks

    if not checks_by_repo and not report.no_checks and not report.errors:
        console.print("[yellow]No open PRs on the current branches.[/yellow]")
        console.print("[dim]Open them with 'gitweave pr create'.[/dim]")
        return

    if checks_by_repo:
        display_checks_status(checks_by_repo, verbose=verbose, failed_only=failed_only)

    console.print()
    for repo_name, number in report.no_checks.items():
        console.print(
            f"[yellow]{repo_name} #{number}: no checks have run[/yellow] "
            "[dim](no CI for this branch, or it hasn't started yet)[/dim]"
        )
    for repo_name in report.no_pr:
        console.print(f"[dim]{repo_name}: no PR on the current branch[/dim]")
    for repo_name, message in report.errors.items():
        console.print(f"[red]{repo_name}: could not read checks: {escape(message)}[/red]")

    if checks_by_repo:
        _print_summary(checks_by_repo, unread=len(report.errors))

    if report.errors:
        sys.exit(1)


def _print_summary(
    checks_by_repo: Mapping[str, Sequence[CheckRunProtocol]], *, unread: int = 0
) -> None:
    """Print the passing/failing totals over the repos that ran checks.

    ``unread`` repos could not be read, so the totals never claim "all".
    """
    total_checks = sum(len(checks) for checks in checks_by_repo.values())
    total_passing = sum(
        1
        for checks in checks_by_repo.values()
        for c in checks
        if c.status == "COMPLETED" and c.conclusion in ("SUCCESS", "NEUTRAL", "SKIPPED")
    )
    total_failing = sum(
        1
        for checks in checks_by_repo.values()
        for c in checks
        if c.status == "COMPLETED"
        and c.conclusion in ("FAILURE", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "ERROR")
    )

    console.print()
    if total_failing > 0 or unread:
        console.print(
            f"[red]Total: {total_failing} failing[/red], "
            f"[green]{total_passing} passing[/green] out of {total_checks} checks"
            + (f", [red]{unread} repo(s) not read[/red]" if unread else "")
        )
    else:
        console.print(
            f"[green]All {total_passing} checks passing[/green] across "
            f"{len(checks_by_repo)} repositories"
        )


plugin = command_to_plugin(
    name="checks",
    description="Show CI/CD check status",
    command_factory=lambda: checks_command,
)

__all__ = ["plugin"]
