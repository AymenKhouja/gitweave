"""PR review TUI command for GitHub provider.

This module provides the `gitweave pr review-tui` command for launching
an interactive terminal UI for reviewing PRs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import click
from rich.progress import Progress, SpinnerColumn, TextColumn

from gitweave.cli.context import pass_context
from gitweave.cli.helpers import console, gitweave_error_handler
from gitweave.core.exceptions import (
    CircularDependencyError,
    PRNotFoundError,
    ValidationError,
)
from gitweave.providers.github.plugins.shared import (
    find_current_branch_prs,
    parse_pr_reference,
)

if TYPE_CHECKING:
    from gitweave.cli import WorkspaceContext
    from gitweave.providers.github.data_types import PRInfo, PRReviewStatus


@click.command(name="review-tui")
@click.option(
    "--related-to",
    help="Review PRs related to specific PR (e.g., 'api-service#123').",
)
@click.option(
    "--repos",
    help="Comma-separated list of specific repos to review.",
)
@pass_context
@gitweave_error_handler
def review_tui_command(
    ctx: WorkspaceContext,
    related_to: str | None,
    repos: str | None,
) -> None:
    """(Experimental) Launch an interactive TUI for reviewing PRs.

    Experimental and still in progress: parts of the display are unfinished,
    and it may change or be removed.

    Opens a terminal-based interface for reviewing cross-repo PRs with
    multi-panel layout, syntax-highlighted diffs, dependency visualization,
    and keyboard navigation.

    The TUI provides:
    - Left panel: PR list with status indicators and dependency info
    - Right panel: PR details with tabs for Diff, Files, and Comments
    - Keyboard navigation: n/p for next/prev PR, o to open in browser

    By default, finds all PRs on the current branch across all repositories.
    Use --related-to to specify a specific PR and find its
    dependencies/dependents.

    Examples:
        gitweave pr review-tui

        gitweave pr review-tui --related-to api-service#123

        gitweave pr review-tui --repos=ml-models,api-service
    """
    try:
        from gitweave.review_tui import run_review_tui
    except ImportError as e:
        console.print(
            "[red]Error:[/red] Textual package not installed.\n\n"
            "[yellow]Suggestion:[/yellow] Install with: pip install textual"
        )
        raise SystemExit(1) from e

    # Parse repos filter if provided
    repo_filter: list[str] | None = None
    if repos:
        repo_filter = [r.strip() for r in repos.split(",")]

    # Determine which PRs to review
    if related_to:
        # Parse the PR reference
        ref_repo, ref_pr_number = parse_pr_reference(related_to)

        if not ref_repo:
            raise ValidationError(
                "Repository name required in PR reference",
                suggestion=(
                    "Use format 'repo-name#123' (e.g., 'api-service#123')."
                ),
            )

        # Verify the PR exists
        pr_info = ctx.github_ops.get_pr_status(ref_repo, ref_pr_number)
        if not pr_info:
            raise PRNotFoundError(
                related_to,
                suggestion=(
                    f"Check that PR #{ref_pr_number} exists in {ref_repo}. "
                    "Use `gitweave pr list` to see existing PRs."
                ),
            )

        console.print(
            f"\n[bold]Finding PRs related to:[/bold] "
            f"[cyan]{ref_repo}[/cyan] #{ref_pr_number}"
        )
        console.print(f"[dim]Title: {pr_info.title}[/dim]\n")

        # Start with the referenced PR
        prs: dict[str, PRInfo] = {ref_repo: pr_info}

        # Get dependencies and dependents
        related_repos: set[str] = set()

        # Add dependencies (upstream)
        try:
            deps = ctx.config.get_dependencies(ref_repo)
            related_repos.update(deps)
        except (KeyError, CircularDependencyError):
            pass

        # Add dependents (downstream)
        try:
            dependents = ctx.config.get_dependents(ref_repo)
            related_repos.update(dependents)
        except (KeyError, CircularDependencyError):
            pass

        # Apply repo filter if provided
        if repo_filter:
            related_repos = related_repos.intersection(set(repo_filter))

        # Find PRs for related repos (same branch name)
        branch = ctx.github_ops.get_current_branch(ref_repo)
        if branch:
            for rel_repo in related_repos:
                try:
                    rel_pr = ctx.github_ops.get_pr_for_branch(rel_repo, branch)
                    if rel_pr:
                        prs[rel_repo] = rel_pr
                except Exception:
                    pass

    else:
        # Find PRs for current branch across all repos
        console.print("\n[bold]Finding PRs for current branch...[/bold]\n")
        prs = find_current_branch_prs(ctx, repo_filter)

    if not prs:
        console.print("[yellow]No PRs found to review.[/yellow]")
        if related_to:
            console.print(f"[dim]No related PRs found for {related_to}.[/dim]")
        else:
            console.print(
                "[dim]Create PRs with 'gitweave pr create' first, "
                "or use --related-to to specify a PR.[/dim]"
            )
        return

    # Fetch review status for each PR
    github_ops = ctx.github_ops
    pr_statuses: dict[str, PRReviewStatus] = {}

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Loading PR data...", total=len(prs))
        for repo_name, pr_info in prs.items():
            progress.update(task, description=f"Loading {repo_name}...")
            status = github_ops.get_pr_review_status(repo_name, pr_info.number)
            if status:
                pr_statuses[repo_name] = status
            progress.advance(task)

    if not pr_statuses:
        console.print("[yellow]No PR review data found.[/yellow]")
        return

    console.print(
        f"[green]Found {len(pr_statuses)} PR(s). Launching TUI...[/green]\n"
    )

    # Launch TUI
    run_review_tui(ctx, pr_statuses)


__all__ = ["plugin"]


# =============================================================================
# Plugin Registration
# =============================================================================

from gitweave.plugins.helpers import command_to_plugin

plugin = command_to_plugin(
    name="review-tui",
    description="Interactive PR review TUI (experimental)",
    command_factory=lambda: review_tui_command,
)
