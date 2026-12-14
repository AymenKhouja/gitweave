"""PR merge command for GitHub provider.

This module provides the `gitweave pr merge` command for merging PRs
in dependency order with validation.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import click
from rich.progress import Progress, SpinnerColumn, TextColumn

from gitweave.cli.context import pass_context
from gitweave.cli.helpers import console, gitweave_error_handler
from gitweave.core.exceptions import MergeBlockedError, MergeConflictError, PRUpdateError
from gitweave.core.types import MergeMethod
from gitweave.providers.github.plugins.shared import get_all_pr_review_statuses

if TYPE_CHECKING:
    from gitweave.cli import WorkspaceContext


def _validate_merge_readiness(
    ctx: WorkspaceContext, repo_names: list[str]
) -> tuple[list[str], dict[str, list[str]]]:
    """Validate PRs are ready to merge.

    Checks that each PR:
    - Exists
    - Is approved (if reviews required)
    - Has all checks passing
    - Is mergeable (no conflicts)
    - Dependencies are already merged (if applicable)

    Args:
        ctx: Workspace context with config and ops.
        repo_names: List of repository names to validate.

    Returns:
        Tuple of (ready_repos, blockers_by_repo) where blockers lists reasons
        why a repo is not ready to merge.
    """
    ready_repos: list[str] = []
    blockers_by_repo: dict[str, list[str]] = {}

    # Get topological order for dependency checking
    sorted_repos = ctx.config.topological_sort(repo_names)

    # Track which repos have been validated as merged or ready
    merged_or_ready: set[str] = set()

    for repo_name in sorted_repos:
        blockers: list[str] = []

        # Get PR status
        status = ctx.github_ops.get_current_branch_pr_status(repo_name)

        if status is None:
            blockers.append("No PR found for current branch")
            blockers_by_repo[repo_name] = blockers
            continue

        # Check review decision
        if status.review_decision == "CHANGES_REQUESTED":
            blockers.append("Changes requested in review")
        elif status.review_decision == "REVIEW_REQUIRED":
            blockers.append("Awaiting required review approval")

        # Check if checks are passing
        if not status.checks_passing:
            failing_checks = [
                c.name
                for c in status.checks
                if c.status == "COMPLETED"
                and c.conclusion
                in ("FAILURE", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "ERROR")
            ]
            if failing_checks:
                blockers.append(f"Failing checks: {', '.join(failing_checks[:3])}")
            else:
                blockers.append("Checks not passing")

        # Check for in-progress checks
        in_progress = [
            c for c in status.checks if c.status in ("IN_PROGRESS", "QUEUED", "PENDING")
        ]
        if in_progress:
            blockers.append(f"{len(in_progress)} check(s) still in progress")

        # Check mergeable status
        if status.mergeable == "CONFLICTING":
            blockers.append("Has merge conflicts")
        elif status.mergeable == "UNKNOWN":
            blockers.append("Mergeable status unknown (may need update)")

        # Check dependencies
        repo_config = ctx.config.repos.get(repo_name)
        if repo_config:
            for dep in repo_config.depends_on:
                if dep in repo_names:
                    if dep not in merged_or_ready:
                        blockers.append(f"Depends on {dep} which must be merged first")
                    continue
                # Dependency is outside this merge: block if it has an open PR from
                # the same feature branch (whatever that repo has checked out locally)
                branch = ctx.git_ops.get_current_branch(repo_name)
                dep_pr = ctx.github_ops.get_pr_for_branch(dep, branch)
                if dep_pr is not None and str(dep_pr.state).upper() == "OPEN":
                    blockers.append(
                        f"Depends on {dep}, whose PR #{dep_pr.number} on {branch} "
                        "is still open: merge it first or include it"
                    )

        if blockers:
            blockers_by_repo[repo_name] = blockers
        else:
            ready_repos.append(repo_name)
            merged_or_ready.add(repo_name)

    return ready_repos, blockers_by_repo


def _merge_prs_in_order(
    ctx: WorkspaceContext,
    repos: list[str],
    merge_method: MergeMethod,
    delete_branch: bool,
    auto: bool,
) -> dict[str, bool]:
    """Merge PRs in dependency order.

    Args:
        ctx: Workspace context with config and ops.
        repos: List of repository names to merge (should be validated first).
        merge_method: Merge method (squash, merge, rebase).
        delete_branch: Whether to delete branch after merge.
        auto: If True, enable auto-merge mode.

    Returns:
        Dictionary mapping repo_name -> success status.
    """
    # Sort by dependencies
    sorted_repos = ctx.config.topological_sort(repos)

    results: dict[str, bool] = {}

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        for repo_name in sorted_repos:
            task = progress.add_task(f"Merging {repo_name}...", total=None)

            try:
                # Get PR number
                status = ctx.github_ops.get_current_branch_pr_status(repo_name)
                if not status:
                    progress.update(
                        task,
                        description=f"[red]FAIL[/red] {repo_name}: No PR found",
                    )
                    results[repo_name] = False
                    # Stop on failure in dependency chain
                    break

                ctx.github_ops.merge_pr(
                    repo_name=repo_name,
                    pr_number=status.pr_info.number,
                    merge_method=merge_method,
                    delete_branch=delete_branch,
                    auto=auto,
                )

                if auto:
                    progress.update(
                        task,
                        description=(
                            f"[green]OK[/green] {repo_name} "
                            "[dim](auto-merge enabled)[/dim]"
                        ),
                    )
                else:
                    progress.update(
                        task,
                        description=f"[green]OK[/green] {repo_name} [dim](merged)[/dim]",
                    )
                results[repo_name] = True

            except MergeConflictError as e:
                progress.update(
                    task,
                    description=f"[red]FAIL[/red] {repo_name}: Merge conflict",
                )
                results[repo_name] = False
                console.print(f"\n[red]Error:[/red] {e.message}")
                if e.suggestion:
                    console.print(f"[yellow]Suggestion:[/yellow] {e.suggestion}")
                break

            except MergeBlockedError as e:
                progress.update(
                    task,
                    description=f"[red]FAIL[/red] {repo_name}: Merge blocked",
                )
                results[repo_name] = False
                console.print(f"\n[red]Error:[/red] {e.message}")
                if e.suggestion:
                    console.print(f"[yellow]Suggestion:[/yellow] {e.suggestion}")
                break

            except PRUpdateError as e:
                progress.update(
                    task,
                    description=f"[red]FAIL[/red] {repo_name}: {e.reason[:30]}...",
                )
                results[repo_name] = False
                console.print(f"\n[red]Error:[/red] {e.message}")
                break

            except Exception as e:
                progress.update(
                    task,
                    description=f"[red]FAIL[/red] {repo_name}: {str(e)[:30]}...",
                )
                results[repo_name] = False
                break

    return results


@click.command(name="merge")
@click.option(
    "--repos",
    help="Comma-separated list of specific repos to merge.",
)
@click.option(
    "--method",
    type=click.Choice(["squash", "merge", "rebase"]),
    default="squash",
    help="Merge method (default: squash).",
)
@click.option(
    "--delete-branch",
    "-d",
    is_flag=True,
    help="Delete branch after merge.",
)
@click.option(
    "--auto",
    is_flag=True,
    help="Enable auto-merge (merge when checks pass).",
)
@click.option(
    "--skip-validation",
    is_flag=True,
    help="Skip readiness validation (use with caution).",
)
@click.option(
    "--yes",
    "-y",
    is_flag=True,
    help="Skip confirmation prompt.",
)
@pass_context
@gitweave_error_handler
def merge_command(
    ctx: WorkspaceContext,
    repos: str | None,
    method: str,
    delete_branch: bool,
    auto: bool,
    skip_validation: bool,
    yes: bool,
) -> None:
    """Merge PRs in dependency order with validation.

    Merges PRs across repositories in topological order based on their
    dependencies. Validates that all PRs are ready to merge before starting.

    The merge order respects repository dependencies to ensure that
    dependent repositories are merged after their dependencies.

    \b
    Examples:
        gitweave pr merge

        gitweave pr merge --method squash --yes

        gitweave pr merge --auto  # Enable auto-merge when checks pass

        gitweave pr merge --repos=ml-models,api-service -d

        gitweave pr merge --skip-validation  # Dangerous - skip checks
    """
    # Parse repos option
    if repos:
        target_repos = [r.strip() for r in repos.split(",")]
    else:
        # Get all repos with PRs on current branch
        statuses = get_all_pr_review_statuses(ctx, None)
        target_repos = list(statuses.keys())

    if not target_repos:
        console.print("[yellow]No PRs found to merge.[/yellow]")
        console.print("[dim]Create PRs with 'gitweave pr create' first.[/dim]")
        return

    # Sort by dependencies
    sorted_repos = ctx.config.topological_sort(target_repos)

    console.print("\n[bold]Merge order (by dependencies):[/bold]")
    console.print(f"  {' -> '.join(sorted_repos)}")
    console.print()

    # Validate merge readiness unless skipped
    if not skip_validation:
        console.print("[cyan]Validating merge readiness...[/cyan]")
        ready_repos, blockers = _validate_merge_readiness(ctx, sorted_repos)

        if blockers:
            console.print("\n[red]Some PRs are not ready to merge:[/red]")
            for repo_name, repo_blockers in blockers.items():
                console.print(f"\n  [cyan]{repo_name}:[/cyan]")
                for blocker in repo_blockers:
                    console.print(f"    [red]-[/red] {blocker}")

            if not ready_repos:
                console.print(
                    "\n[red]No PRs are ready to merge. "
                    "Fix the issues above first.[/red]"
                )
                console.print(
                    "[dim]Use 'gitweave pr review-status' to see detailed "
                    "status.[/dim]"
                )
                return

            console.print(
                f"\n[yellow]Only {len(ready_repos)} of {len(sorted_repos)} "
                f"PRs are ready.[/yellow]"
            )

            if not yes:
                if not click.confirm("Merge only the ready PRs?"):
                    console.print("[yellow]Aborted.[/yellow]")
                    return

            # Update target repos to only ready ones
            sorted_repos = [r for r in sorted_repos if r in ready_repos]
        else:
            console.print(
                f"[green]All {len(sorted_repos)} PRs are ready to "
                f"merge.[/green]"
            )
    else:
        console.print(
            "[yellow]Warning: Skipping validation (--skip-validation).[/yellow]"
        )

    # Show merge plan
    console.print(f"\n[bold]Will merge {len(sorted_repos)} PR(s):[/bold]")
    for repo_name in sorted_repos:
        status = ctx.github_ops.get_current_branch_pr_status(repo_name)
        if status:
            console.print(
                f"  [cyan]-[/cyan] {repo_name} (PR #{status.pr_info.number})"
            )
        else:
            console.print(f"  [cyan]-[/cyan] {repo_name}")

    console.print(f"\n[bold]Merge method:[/bold] {method}")
    if delete_branch:
        console.print("[bold]Delete branch after merge:[/bold] Yes")
    if auto:
        console.print(
            "[bold]Auto-merge mode:[/bold] Enabled "
            "(will merge when checks pass)"
        )

    # Confirm
    if not yes:
        if not click.confirm("\nProceed with merge?"):
            console.print("[yellow]Aborted.[/yellow]")
            return

    console.print()

    # Execute merges
    # method is constrained by click.Choice to be a valid MergeMethod
    results = _merge_prs_in_order(
        ctx,
        sorted_repos,
        merge_method=cast("MergeMethod", method),
        delete_branch=delete_branch,
        auto=auto,
    )

    # Summary
    success_count = sum(1 for success in results.values() if success)
    failure_count = len(results) - success_count

    console.print()
    if failure_count == 0:
        if auto:
            console.print(
                f"[bold green]Successfully enabled auto-merge for "
                f"{success_count} PR(s).[/bold green]"
            )
            console.print(
                "[dim]PRs will be merged automatically when all checks "
                "pass.[/dim]"
            )
        else:
            console.print(
                f"[bold green]Successfully merged {success_count} "
                f"PR(s).[/bold green]"
            )
    else:
        console.print(
            f"[yellow]Merged {success_count} PR(s), "
            f"{failure_count} failed.[/yellow]"
        )
        console.print(
            "[dim]Use 'gitweave pr review-status' to check the current "
            "state.[/dim]"
        )


__all__ = ["plugin"]


# =============================================================================
# Plugin Registration
# =============================================================================

from gitweave.plugins.helpers import command_to_plugin

plugin = command_to_plugin(
    name="merge",
    description="Merge PRs in dependency order",
    command_factory=lambda: merge_command,
)
