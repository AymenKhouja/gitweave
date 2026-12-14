"""Shared utilities for GitHub PR command plugins.

This module contains helper functions, display utilities, and common
operations that are shared across multiple PR command plugins.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import subprocess
from collections.abc import Mapping
from typing import TYPE_CHECKING

import yaml
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.prompt import Prompt
from rich.table import Table
from rich.tree import Tree

from gitweave.cli.helpers import console
from gitweave.core.exceptions import (
    CircularDependencyError,
    GitHubError,
    GitWeaveError,
    ValidationError,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from gitweave.cli import WorkspaceContext
    from gitweave.providers.base import CheckRunProtocol
    from gitweave.providers.github.data_types import PRInfo, PRReviewStatus


# =============================================================================
# Summaries File Handling
# =============================================================================


def load_summaries_file(summaries_file: str) -> dict[str, dict[str, str]]:
    """Load per-repo summaries from a YAML file.

    Args:
        summaries_file: Path to the YAML summaries file.

    Returns:
        Dictionary with 'default' and 'repos' keys containing title/body mappings.

    Raises:
        ValidationError: If the file format is invalid.
    """
    try:
        with open(summaries_file) as f:
            data = yaml.safe_load(f)
    except yaml.YAMLError as e:
        raise ValidationError(
            f"Invalid YAML in summaries file: {e}",
            suggestion="Check the YAML syntax in your summaries file.",
        ) from e
    except OSError as e:
        raise ValidationError(
            f"Cannot read summaries file: {e}",
            suggestion="Ensure the file exists and is readable.",
        ) from e

    if not isinstance(data, dict):
        raise ValidationError(
            "Summaries file must be a YAML dictionary",
            suggestion="Format: default: {title: ..., body: ...}, repos: {...}",
        )

    return data


def get_repo_summary(
    repo_name: str,
    summaries: Mapping[str, object],
    default_title: str | None,
    default_body: str | None,
) -> tuple[str, str]:
    """Get title and body for a specific repo from summaries.

    Args:
        repo_name: The repository name.
        summaries: The loaded summaries dictionary.
        default_title: Fallback title if not in summaries.
        default_body: Fallback body if not in summaries.

    Returns:
        Tuple of (title, body) for the repository.
    """
    # Check repo-specific summary first
    repos_summaries = summaries.get("repos", {})
    if isinstance(repos_summaries, dict) and repo_name in repos_summaries:
        repo_summary = repos_summaries[repo_name]
        if isinstance(repo_summary, dict):
            title = str(repo_summary.get("title", ""))
            body = str(repo_summary.get("body", ""))
            if title:
                return title, body

    # Fall back to default in summaries file
    default_summary = summaries.get("default", {})
    if isinstance(default_summary, dict):
        title = str(default_summary.get("title", ""))
        body = str(default_summary.get("body", ""))
        if title:
            return title, body

    # Fall back to provided defaults
    return default_title or "", default_body or ""


def prompt_interactive_summary(
    repo_name: str,
    current_branch: str,
) -> tuple[str, str]:
    """Interactively prompt user for title and body for a repository.

    Args:
        repo_name: The repository name.
        current_branch: The current branch name.

    Returns:
        Tuple of (title, body) from user input.
    """
    console.print(f"\n[bold cyan]Configure PR for {repo_name}[/bold cyan]")
    console.print(f"  [dim]Branch: {current_branch}[/dim]\n")

    title = Prompt.ask("  [cyan]Title[/cyan]")
    body = Prompt.ask(
        "  [cyan]Body[/cyan] [dim](optional, press Enter to skip)[/dim]",
        default="",
    )

    return title, body


# =============================================================================
# PR Reference Parsing
# =============================================================================


def parse_pr_reference(pr_ref: str) -> tuple[str, int]:
    """Parse PR reference like 'api-service#123' or '#123'.

    Args:
        pr_ref: PR reference string in the format 'repo#number' or '#number'.

    Returns:
        Tuple of (repo_name, pr_number).

    Raises:
        ValidationError: If the format is invalid.

    Example:
        >>> parse_pr_reference("api-service#123")
        ('api-service', 123)
        >>> parse_pr_reference("#456")
        ('', 456)
    """
    if "#" not in pr_ref:
        raise ValidationError(
            f"Invalid PR reference format: '{pr_ref}'",
            suggestion="Use format 'repo-name#123' or '#123' (e.g., 'api-service#123').",
            field="pr_ref",
            value=pr_ref,
        )

    parts = pr_ref.split("#", 1)
    repo_name = parts[0].strip()
    pr_number_str = parts[1].strip()

    try:
        pr_number = int(pr_number_str)
    except ValueError as e:
        raise ValidationError(
            f"Invalid PR number: '{pr_number_str}'",
            suggestion="PR number must be a positive integer.",
            field="pr_number",
            value=pr_number_str,
        ) from e

    if pr_number <= 0:
        raise ValidationError(
            f"PR number must be positive: {pr_number}",
            suggestion="PR number must be a positive integer.",
            field="pr_number",
            value=pr_number,
        )

    return repo_name, pr_number


# =============================================================================
# PR Finding Helpers
# =============================================================================


def _raise_if_unread(failures: list[str]) -> None:
    """Fail when a repo's PRs could not be read: missing PRs are not "no PRs"."""
    if failures:
        raise GitHubError(
            "Could not read the PRs of every repo:\n  " + "\n  ".join(failures),
            suggestion="Check that gh works: `gh auth status`.",
        )


def find_current_branch_prs(
    ctx: WorkspaceContext,
    repo_filter: list[str] | None = None,
) -> dict[str, PRInfo]:
    """Find PRs for current branch across repos.

    Args:
        ctx: Workspace context with config and git_ops.
        repo_filter: Optional list of repo names to filter by.

    Returns:
        Dictionary mapping repo_name to PRInfo for repos with PRs.
    """
    prs: dict[str, PRInfo] = {}
    failures: list[str] = []

    # Determine target repos
    if repo_filter:
        target_repos = repo_filter
    else:
        target_repos = ctx.config.repo_names

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
        transient=True,
    ) as progress:
        task = progress.add_task("Finding PRs...", total=len(target_repos))

        for repo_name in target_repos:
            progress.update(task, description=f"Checking {repo_name}...")

            try:
                # Get current branch for this repo
                branch = ctx.github_ops.get_current_branch(repo_name)
                if not branch:
                    progress.advance(task)
                    continue

                # Get PR for this branch
                pr_info = ctx.github_ops.get_pr_for_branch(repo_name, branch)
                if pr_info:
                    prs[repo_name] = pr_info

            except Exception as e:
                failures.append(f"{repo_name}: {e.message if isinstance(e, GitWeaveError) else e}")

            progress.advance(task)

    _raise_if_unread(failures)
    return prs


def get_all_pr_review_statuses(
    ctx: WorkspaceContext, repos: list[str] | None = None
) -> dict[str, PRReviewStatus]:
    """Get review status for all repos with PRs on current branch.

    Args:
        ctx: Workspace context with config and ops.
        repos: Optional list of specific repos to check. If None, checks all repos.

    Returns:
        Dictionary mapping repo_name -> PRReviewStatus for repos with PRs.
    """
    statuses: dict[str, PRReviewStatus] = {}
    failures: list[str] = []

    # Determine which repos to check
    if repos:
        target_repos = repos
    else:
        target_repos = ctx.config.repo_names

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
        transient=True,
    ) as progress:
        task = progress.add_task("Fetching PR review statuses...", total=len(target_repos))

        for repo_name in target_repos:
            progress.update(task, description=f"Checking {repo_name}...")

            try:
                status = ctx.github_ops.get_current_branch_pr_status(repo_name)
                if status:
                    statuses[repo_name] = status
            except Exception as e:
                failures.append(f"{repo_name}: {e.message if isinstance(e, GitWeaveError) else e}")

            progress.advance(task)

    _raise_if_unread(failures)
    return statuses


@dataclass(slots=True)
class PRChecksReport:
    """What `pr checks` found in each repo.

    Attributes:
        checks: Repo -> check runs, for PRs that have at least one check.
        no_checks: Repo -> PR number, for PRs where no check has run.
        no_pr: Repos whose current branch has no open PR.
        errors: Repo -> error message, for repos whose PR status could not be read.
    """

    checks: dict[str, Sequence[CheckRunProtocol]] = field(default_factory=dict)
    no_checks: dict[str, int] = field(default_factory=dict)
    no_pr: list[str] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)


def get_all_pr_checks(ctx: WorkspaceContext, repos: list[str] | None = None) -> PRChecksReport:
    """Get check runs for the PR on each repo's current branch.

    Args:
        ctx: Workspace context with config and ops.
        repos: Optional list of specific repos to check. If None, checks all repos.

    Returns:
        A PRChecksReport saying, for every repo, whether it has checks, a PR
        without checks, no PR, or an error.
    """
    report = PRChecksReport()
    target_repos = repos or ctx.config.repo_names

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
        transient=True,
    ) as progress:
        task = progress.add_task("Fetching PR checks...", total=len(target_repos))

        for repo_name in target_repos:
            progress.update(task, description=f"Checking {repo_name}...")
            try:
                status = ctx.github_ops.get_current_branch_pr_status(repo_name)
            except Exception as e:  # noqa: BLE001 - reported to the user per repo
                report.errors[repo_name] = str(e) or type(e).__name__
            else:
                if status is None:
                    report.no_pr.append(repo_name)
                elif status.checks:
                    report.checks[repo_name] = status.checks
                else:
                    report.no_checks[repo_name] = status.pr_info.number
            progress.advance(task)

    return report


# =============================================================================
# Display Helpers
# =============================================================================


def display_review_status_table(statuses: dict[str, PRReviewStatus]) -> Table:
    """Display review status in a Rich table.

    Args:
        statuses: Dictionary mapping repo_name -> PRReviewStatus.

    Returns:
        Rich Table object (for use with Live display).
    """
    table = Table(title="PR Review Status", show_header=True, header_style="bold")
    table.add_column("Repository", style="cyan")
    table.add_column("PR #", justify="right", style="white")
    table.add_column("Reviews", justify="center")
    table.add_column("Approval", justify="center")
    table.add_column("Mergeable", justify="center")
    table.add_column("Checks", justify="center")

    for repo_name, status in statuses.items():
        # Format reviews as "approvals/changes_requested/comments"
        reviews_str = (
            f"{status.num_approvals}/{status.num_changes_requested}/{status.num_comments}"
        )

        # Color-code approval status
        review_decision = status.review_decision
        if review_decision == "APPROVED":
            approval_str = "[green]APPROVED[/green]"
        elif review_decision == "CHANGES_REQUESTED":
            approval_str = "[red]CHANGES[/red]"
        elif review_decision == "REVIEW_REQUIRED":
            approval_str = "[yellow]PENDING[/yellow]"
        else:
            # No review required or not reviewed yet
            approval_str = "[dim]N/A[/dim]"

        # Color-code mergeable status
        if status.mergeable == "MERGEABLE":
            mergeable_str = "[green]YES[/green]"
        elif status.mergeable == "CONFLICTING":
            mergeable_str = "[red]CONFLICT[/red]"
        else:
            mergeable_str = "[yellow]UNKNOWN[/yellow]"

        # Format checks as "passing/total" with status
        total_checks = len(status.checks)
        passing_checks = sum(
            1
            for c in status.checks
            if c.status == "COMPLETED" and c.conclusion in ("SUCCESS", "NEUTRAL", "SKIPPED")
        )
        in_progress_checks = sum(
            1 for c in status.checks if c.status in ("IN_PROGRESS", "QUEUED", "PENDING")
        )

        if total_checks == 0:
            checks_str = "[dim]N/A[/dim]"
        elif status.checks_passing:
            if in_progress_checks > 0:
                checks_str = f"[yellow]{passing_checks}/{total_checks}[/yellow]"
            else:
                checks_str = f"[green]{passing_checks}/{total_checks}[/green]"
        else:
            checks_str = f"[red]{passing_checks}/{total_checks}[/red]"

        table.add_row(
            repo_name,
            f"#{status.pr_info.number}",
            reviews_str,
            approval_str,
            mergeable_str,
            checks_str,
        )

    return table


def print_review_status_summary(statuses: dict[str, PRReviewStatus]) -> None:
    """Print summary line for review status.

    Args:
        statuses: Dictionary mapping repo_name -> PRReviewStatus.
    """
    ready_count = 0
    blocked_count = 0
    pending_count = 0

    for status in statuses.values():
        review_decision = status.review_decision
        in_progress_checks = sum(
            1 for c in status.checks if c.status in ("IN_PROGRESS", "QUEUED", "PENDING")
        )

        is_approved = review_decision == "APPROVED" or review_decision is None
        is_mergeable = status.mergeable == "MERGEABLE"
        is_checks_ok = status.checks_passing and in_progress_checks == 0

        if is_approved and is_mergeable and is_checks_ok:
            ready_count += 1
        elif in_progress_checks > 0 or review_decision == "REVIEW_REQUIRED":
            pending_count += 1
        else:
            blocked_count += 1

    console.print()
    summary_parts = []
    if ready_count > 0:
        summary_parts.append(f"[green]{ready_count} ready to merge[/green]")
    if blocked_count > 0:
        summary_parts.append(f"[red]{blocked_count} blocked[/red]")
    if pending_count > 0:
        summary_parts.append(f"[yellow]{pending_count} pending[/yellow]")

    if summary_parts:
        console.print("Summary: " + ", ".join(summary_parts))


def display_checks_status(
    checks_by_repo: dict[str, Sequence[CheckRunProtocol]],
    verbose: bool = False,
    failed_only: bool = False,
) -> None:
    """Display checks in grouped format.

    Args:
        checks_by_repo: Dictionary mapping repo_name -> Sequence of CheckRunProtocol.
        verbose: If True, show individual check details.
        failed_only: If True, only show failing checks.
    """
    if not verbose:
        # Summary table mode
        table = Table(title="CI/CD Check Status", show_header=True, header_style="bold")
        table.add_column("Repository", style="cyan")
        table.add_column("Passing", justify="right", style="green")
        table.add_column("Failing", justify="right", style="red")
        table.add_column("Pending", justify="right", style="yellow")
        table.add_column("Total", justify="right", style="white")

        for repo_name, checks in checks_by_repo.items():
            passing = sum(
                1
                for c in checks
                if c.status == "COMPLETED"
                and c.conclusion in ("SUCCESS", "NEUTRAL", "SKIPPED")
            )
            failing = sum(
                1
                for c in checks
                if c.status == "COMPLETED"
                and c.conclusion
                in ("FAILURE", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "ERROR")
            )
            pending = sum(
                1 for c in checks if c.status in ("IN_PROGRESS", "QUEUED", "PENDING")
            )
            total = len(checks)

            # Skip if failed_only and no failures
            if failed_only and failing == 0:
                continue

            table.add_row(
                repo_name,
                str(passing),
                str(failing) if failing > 0 else "[dim]0[/dim]",
                str(pending) if pending > 0 else "[dim]0[/dim]",
                str(total),
            )

        console.print(table)

    else:
        # Verbose mode - show individual checks using Tree
        for repo_name, checks in checks_by_repo.items():
            # Filter checks if failed_only
            if failed_only:
                display_checks = [
                    c
                    for c in checks
                    if c.status == "COMPLETED"
                    and c.conclusion
                    in ("FAILURE", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "ERROR")
                ]
                if not display_checks:
                    continue
            else:
                display_checks = list(checks)

            tree = Tree(f"[cyan bold]{repo_name}[/cyan bold]")

            for check in display_checks:
                # Determine status icon and color
                if check.status == "COMPLETED":
                    if check.conclusion in ("SUCCESS", "NEUTRAL", "SKIPPED"):
                        icon = "[green]OK[/green]"
                    else:
                        icon = "[red]FAIL[/red]"
                elif check.status in ("IN_PROGRESS", "QUEUED", "PENDING"):
                    icon = "[yellow]...[/yellow]"
                else:
                    icon = "[dim]?[/dim]"

                # Build check line
                check_line = f"{icon} {check.name}"
                if check.conclusion and check.status == "COMPLETED":
                    check_line += f" [dim]({check.conclusion})[/dim]"
                elif check.status in ("IN_PROGRESS", "QUEUED", "PENDING"):
                    check_line += f" [dim]({check.status})[/dim]"

                tree.add(check_line)

            console.print(tree)
            console.print()


def display_pr_results(
    prs_created: dict[str, PRInfo],
    no_link: bool = False,
) -> None:
    """Display results of PR creation in a beautiful table.

    Args:
        prs_created: Dictionary mapping repo names to PRInfo.
        no_link: Whether cross-linking was disabled.
    """
    if not prs_created:
        console.print("\n[yellow]No PRs were created.[/yellow]")
        return

    console.print(
        f"\n[bold green]Successfully created {len(prs_created)} PR(s):[/bold green]\n"
    )

    table = Table(title="Created Pull Requests", show_header=True, header_style="bold")
    table.add_column("Repository", style="cyan")
    table.add_column("PR #", justify="right", style="white")
    table.add_column("URL", style="blue underline")

    for repo, pr in prs_created.items():
        table.add_row(repo, f"#{pr.number}", pr.url)

    console.print(table)

    if not no_link and len(prs_created) > 1:
        console.print(
            "\n[green]OK[/green] Each PR includes links to related PRs in other repos!"
        )
        console.print(
            "[dim]Tip: Reviewers can easily navigate between all related changes.[/dim]"
        )
    elif len(prs_created) == 1:
        console.print(
            "\n[dim]Tip: Create changes in multiple repos to see cross-linking in action![/dim]"
        )


# =============================================================================
# Dependency Tree Helpers
# =============================================================================


def build_dependency_tree(
    ctx: WorkspaceContext,
    prs: dict[str, PRInfo],
    only_dependencies: bool = False,
    only_dependents: bool = False,
) -> dict[str, list[str]]:
    """Build dependency tree for PRs.

    Args:
        ctx: Workspace context with config.
        prs: Dictionary of repo names to PRInfo.
        only_dependencies: If True, only include upstream dependencies.
        only_dependents: If True, only include downstream dependents.

    Returns:
        Dictionary mapping repo_name to list of its direct dependents.
    """
    tree: dict[str, list[str]] = {}
    pr_repos = set(prs.keys())

    for repo_name in pr_repos:
        tree[repo_name] = []

    # Build the tree based on dependencies
    for repo_name in pr_repos:
        try:
            repo_config = ctx.config.get_repo(repo_name)

            # For each dependency of this repo that also has a PR
            for dep in repo_config.depends_on:
                if dep in pr_repos:
                    # dep is a dependency of repo_name
                    # So repo_name is a dependent of dep
                    if not only_dependencies:
                        tree[dep].append(repo_name)

        except KeyError:
            # Repo not found in config
            pass

    # If only_dependencies, we need to filter to show only deps
    if only_dependencies:
        # Reverse the logic - show what each repo depends on
        tree = {repo: [] for repo in pr_repos}
        for repo_name in pr_repos:
            try:
                repo_config = ctx.config.get_repo(repo_name)
                for dep in repo_config.depends_on:
                    if dep in pr_repos:
                        tree[repo_name].append(dep)
            except KeyError:
                pass

    return tree


def display_pr_tree(
    ctx: WorkspaceContext,
    prs: dict[str, PRInfo],
    opened: dict[str, bool],
    tree_structure: dict[str, list[str]],
) -> None:
    """Display dependency tree with opened status.

    Args:
        ctx: Workspace context.
        prs: Dictionary of repo names to PRInfo.
        opened: Dictionary of repo names to success status.
        tree_structure: Dictionary mapping repo -> list of dependents.
    """
    # Find root nodes (repos that have no dependencies in our PR set)
    all_repos = set(prs.keys())
    dependent_repos: set[str] = set()
    for deps in tree_structure.values():
        dependent_repos.update(deps)

    # Roots are repos that are not dependents of any other repo in our set
    root_repos = all_repos - dependent_repos

    # If all repos are interconnected, use topological sort to find the first ones
    if not root_repos:
        try:
            sorted_repos = ctx.config.topological_sort(list(all_repos))
            root_repos = {sorted_repos[0]} if sorted_repos else all_repos
        except CircularDependencyError:
            root_repos = all_repos

    # Sort roots for deterministic output
    root_repos_sorted = sorted(root_repos)

    tree = Tree("[bold cyan]Dependency Tree:[/bold cyan]")

    def add_repo_to_tree(parent: Tree, repo_name: str, visited: set[str]) -> None:
        """Recursively add repo and its dependents to the tree."""
        if repo_name in visited:
            return
        visited.add(repo_name)

        pr = prs.get(repo_name)
        success = opened.get(repo_name, False)

        # Format the tree node
        if pr:
            status_icon = "[green]OK[/green]" if success else "[red]FAIL[/red]"
            # Truncate title if too long
            title = pr.title[:40] + "..." if len(pr.title) > 40 else pr.title
            label = (
                f"{status_icon} [cyan]{repo_name}[/cyan] #{pr.number} "
                f'[dim]"{title}"[/dim]'
            )
        else:
            label = f"[yellow]?[/yellow] [cyan]{repo_name}[/cyan] [dim](no PR)[/dim]"

        branch = parent.add(label)

        # Add dependents
        dependents = tree_structure.get(repo_name, [])
        for dep in sorted(dependents):
            add_repo_to_tree(branch, dep, visited)

    visited: set[str] = set()
    for root in root_repos_sorted:
        add_repo_to_tree(tree, root, visited)

    # Add any repos that weren't visited (disconnected from the tree)
    for repo_name in sorted(all_repos - visited):
        add_repo_to_tree(tree, repo_name, visited)

    console.print(tree)


def generate_review_order(
    ctx: WorkspaceContext,
    prs: dict[str, PRInfo],
) -> list[tuple[str, str]]:
    """Generate recommended review order with reasons.

    Args:
        ctx: Workspace context.
        prs: Dictionary of repo names to PRInfo.

    Returns:
        List of (repo_name, reason) tuples in recommended review order.
    """
    pr_repos = list(prs.keys())

    # Sort by dependencies
    try:
        sorted_repos = ctx.config.topological_sort(pr_repos)
    except CircularDependencyError:
        sorted_repos = pr_repos

    result: list[tuple[str, str]] = []

    for repo_name in sorted_repos:
        try:
            repo_config = ctx.config.get_repo(repo_name)

            # Determine reason based on dependencies
            deps_in_prs = [d for d in repo_config.depends_on if d in prs]

            if not deps_in_prs:
                # No dependencies in PR set - this is a base/root
                reason = "base library - review first"
            else:
                # Has dependencies
                reason = f"depends on {', '.join(deps_in_prs)}"

        except KeyError:
            reason = "standalone"

        result.append((repo_name, reason))

    return result


# =============================================================================
# Browser Helpers
# =============================================================================


def open_pr_in_browser(
    ctx: WorkspaceContext,
    repo_name: str,
    pr_number: int,
) -> bool:
    """Open PR in browser using gh CLI.

    Args:
        ctx: Workspace context.
        repo_name: The repository name.
        pr_number: The PR number to open.

    Returns:
        True if successful, False otherwise.
    """
    repo_path = ctx.github_ops.repos_dir / repo_name

    if not repo_path.is_dir():
        return False

    try:
        result = subprocess.run(
            ["gh", "pr", "view", str(pr_number), "--web"],
            cwd=repo_path,
            capture_output=True,
            text=True,
            check=False,
        )
        return result.returncode == 0
    except FileNotFoundError:
        # gh CLI not found
        return False
    except Exception:
        return False


__all__ = [
    # Summaries
    "load_summaries_file",
    "get_repo_summary",
    "prompt_interactive_summary",
    # PR Reference
    "parse_pr_reference",
    # PR Finding
    "find_current_branch_prs",
    "get_all_pr_review_statuses",
    "PRChecksReport",
    "get_all_pr_checks",
    # Display
    "display_review_status_table",
    "print_review_status_summary",
    "display_checks_status",
    "display_pr_results",
    # Dependency Tree
    "build_dependency_tree",
    "display_pr_tree",
    "generate_review_order",
    # Browser
    "open_pr_in_browser",
]
