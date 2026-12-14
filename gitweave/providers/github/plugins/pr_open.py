"""PR open command for GitHub provider.

This module provides the `gitweave pr open` command for opening related PRs
in browser tabs.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

import click
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn

from gitweave.cli.context import pass_context
from gitweave.cli.helpers import console, gitweave_error_handler
from gitweave.core.exceptions import (
    CircularDependencyError,
    PRNotFoundError,
    ValidationError,
)
from gitweave.providers.github.plugins.shared import (
    build_dependency_tree,
    display_pr_tree,
    find_current_branch_prs,
    generate_review_order,
    open_pr_in_browser,
    parse_pr_reference,
)

if TYPE_CHECKING:
    from gitweave.cli import WorkspaceContext
    from gitweave.providers.github.data_types import PRInfo


@click.command(name="open")
@click.option(
    "--related-to",
    help="Open PRs related to specific PR (e.g., 'api-service#123').",
)
@click.option(
    "--only-dependencies",
    is_flag=True,
    help="Open only upstream dependencies.",
)
@click.option(
    "--only-dependents",
    is_flag=True,
    help="Open only downstream dependents.",
)
@click.option(
    "--repos",
    help="Comma-separated list of specific repos.",
)
@pass_context
@gitweave_error_handler
def open_command(
    ctx: WorkspaceContext,
    related_to: str | None,
    only_dependencies: bool,
    only_dependents: bool,
    repos: str | None,
) -> None:
    """Open related PRs in browser tabs.

    Opens all PRs for the current branch across repositories in your
    browser, organized by dependency order. This helps reviewers quickly
    access all related PRs for a multi-repo change.

    By default, finds all PRs on the current branch across all repositories.
    Use --related-to to specify a specific PR and find its
    dependencies/dependents.

    The command opens PRs in dependency order (base libraries first) with
    a small delay between tabs to avoid overwhelming the browser.

    Examples:
        gitweave pr open

        gitweave pr open --related-to api-service#123

        gitweave pr open --only-dependencies

        gitweave pr open --repos=ml-models,api-service
    """
    # Validate mutually exclusive flags
    if only_dependencies and only_dependents:
        raise ValidationError(
            "Cannot specify both --only-dependencies and --only-dependents",
            suggestion="Choose one filter or omit both to see all related PRs.",
        )

    # Parse repos filter if provided
    repo_filter: list[str] | None = None
    if repos:
        repo_filter = [r.strip() for r in repos.split(",")]

    # Determine which PRs to open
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

        if not only_dependents:
            # Add dependencies (upstream)
            try:
                deps = ctx.config.get_dependencies(ref_repo)
                related_repos.update(deps)
            except (KeyError, CircularDependencyError):
                pass

        if not only_dependencies:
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
        console.print("[yellow]No PRs found on current branch.[/yellow]")
        if related_to:
            console.print(f"[dim]No related PRs found for {related_to}.[/dim]")
        else:
            console.print(
                "[dim]Create PRs with 'gitweave pr create' first, "
                "or use --related-to to specify a PR.[/dim]"
            )
        return

    # Build dependency tree for display
    tree_structure = build_dependency_tree(
        ctx, prs, only_dependencies, only_dependents
    )

    # Sort PRs by dependency order for opening
    pr_repos = list(prs.keys())
    try:
        sorted_repos = ctx.config.topological_sort(pr_repos)
    except CircularDependencyError:
        sorted_repos = pr_repos

    # Show what we're about to open
    console.print(
        Panel(
            f"[bold]Opening {len(prs)} related PR(s) in browser...[/bold]",
            title="PR Open",
            border_style="cyan",
        )
    )
    console.print()

    # Open PRs in browser with progress
    opened: dict[str, bool] = {}

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        for i, repo_name in enumerate(sorted_repos):
            if repo_name not in prs:
                continue

            pr = prs[repo_name]
            task = progress.add_task(
                f"Opening {repo_name} #{pr.number}...",
                total=None,
            )

            success = open_pr_in_browser(ctx, repo_name, pr.number)
            opened[repo_name] = success

            if success:
                progress.update(
                    task,
                    description=(
                        f"[green]OK[/green] {repo_name} #{pr.number}"
                    ),
                )
            else:
                progress.update(
                    task,
                    description=(
                        f"[red]FAIL[/red] {repo_name} #{pr.number}"
                    ),
                )

            # Small delay between opens to avoid overwhelming browser
            if i < len(sorted_repos) - 1:
                time.sleep(0.5)

    console.print()

    # Display the dependency tree
    display_pr_tree(ctx, prs, opened, tree_structure)

    # Summary
    success_count = sum(1 for v in opened.values() if v)
    fail_count = len(opened) - success_count

    console.print()
    if fail_count == 0:
        console.print(
            f"[bold green]Opened {success_count} PR(s) in dependency "
            f"order[/bold green]"
        )
    else:
        console.print(
            f"[yellow]Opened {success_count} PR(s), "
            f"{fail_count} failed to open[/yellow]"
        )

    # Show review order recommendation
    if len(prs) > 1:
        console.print()
        console.print("[bold cyan]Review order recommendation:[/bold cyan]")
        review_order = generate_review_order(ctx, prs)
        for i, (repo_name, reason) in enumerate(review_order, 1):
            pr_info = prs.get(repo_name)
            if pr_info:
                console.print(
                    f"   {i}. [cyan]{repo_name}[/cyan] #{pr_info.number} "
                    f"[dim]({reason})[/dim]"
                )


__all__ = ["plugin"]


# =============================================================================
# Plugin Registration
# =============================================================================

from gitweave.plugins.helpers import command_to_plugin

plugin = command_to_plugin(
    name="open",
    description="Open PRs in browser",
    command_factory=lambda: open_command,
)
