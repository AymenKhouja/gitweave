"""PR edit command for GitHub provider.

This module provides the `gitweave pr edit` command for editing existing
pull requests.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import click

from gitweave.cli.context import err_console, pass_context
from gitweave.cli.helpers import console, gitweave_error_handler

if TYPE_CHECKING:
    from gitweave.cli import WorkspaceContext


@click.command(name="edit")
@click.argument("repo")
@click.option("--title", "-t", help="New PR title.")
@click.option("--body", "-b", help="New PR body/description.")
@click.option(
    "--interactive",
    "-i",
    is_flag=True,
    help="Open editor for PR body.",
)
@pass_context
@gitweave_error_handler
def edit_command(
    ctx: WorkspaceContext,
    repo: str,
    title: str | None,
    body: str | None,
    interactive: bool,
) -> None:
    """Edit an existing pull request.

    Modify the title or body of an existing PR for the current branch
    in a specific repository.

    With --interactive, opens your default editor (from $EDITOR or $VISUAL)
    to edit the PR body with the current content pre-populated.

    \b
    Examples:
        gitweave pr edit ml-models --title "New title"

        gitweave pr edit ml-models --body "New description"

        gitweave pr edit ml-models --title "New title" --body "New body"

        gitweave pr edit ml-models --interactive
    """
    # Validate inputs
    if not title and not body and not interactive:
        err_console.print(
            "[red]Error:[/red] Must provide --title, --body, or --interactive"
        )
        console.print("[dim]Use 'gitweave pr edit --help' for usage.[/dim]")
        raise SystemExit(1)

    # Check if repo exists
    repo_path = ctx.git_ops.repos_dir / repo
    # .git is a file in submodules, worktrees and --separate-git-dir clones
    if not repo_path.is_dir() or not (repo_path / ".git").exists():
        err_console.print(f"[red]Error:[/red] Repository '{repo}' not found.")
        console.print(f"[dim]Expected path: {repo_path}[/dim]")
        raise SystemExit(1)

    # Get current branch
    try:
        branch = ctx.github_ops.get_current_branch(repo)
        if not branch:
            err_console.print(
                f"[red]Error:[/red] Could not determine current branch for "
                f"{repo}"
            )
            raise SystemExit(1)
    except Exception as e:
        err_console.print(f"[red]Error:[/red] Failed to get current branch: {e}")
        raise SystemExit(1) from None

    # Check for existing PR
    pr_info = ctx.github_ops.get_pr_for_branch(repo, branch)
    if not pr_info:
        err_console.print(f"[red]Error:[/red] No PR found for branch '{branch}' in {repo}.")
        console.print("[dim]Create a PR first with 'gitweave pr create'[/dim]")
        raise SystemExit(1)

    console.print(
        f"\n[bold]Editing PR #{pr_info.number}:[/bold] {pr_info.title}"
    )
    console.print(f"[dim]Repository: {repo}[/dim]")
    console.print(f"[dim]Branch: {branch}[/dim]")
    console.print(f"[dim]URL: {pr_info.url}[/dim]\n")

    # Handle interactive mode for body
    if interactive:
        # Get current PR body
        current_body = ctx.github_ops.get_pr_body(repo, pr_info.number)
        if current_body is None:
            current_body = ""

        console.print("[dim]Opening editor for PR body...[/dim]")

        # Open editor with current content
        edited_body = click.edit(current_body)

        if edited_body is None:
            console.print("[yellow]Editor closed without changes.[/yellow]")
            if not title:
                return
        else:
            body = edited_body.strip()
            console.print("[green]Body updated from editor.[/green]")

    # Update title if provided
    if title:
        console.print("[cyan]Updating title...[/cyan]")
        try:
            ctx.github_ops.update_pr_title(repo, pr_info.number, title)
            console.print(f"  [green]OK[/green] Title updated to: {title}")
        except Exception as e:
            console.print(f"  [red]FAIL[/red] Failed to update title: {e}")
            raise SystemExit(1) from None

    # Update body if provided
    if body is not None:
        console.print("[cyan]Updating body...[/cyan]")
        try:
            ctx.github_ops.update_pr_body(repo, pr_info.number, body)
            body_preview = body[:50] + "..." if len(body) > 50 else body
            console.print(f"  [green]OK[/green] Body updated: {body_preview}")
        except Exception as e:
            console.print(f"  [red]FAIL[/red] Failed to update body: {e}")
            raise SystemExit(1) from None

    console.print("\n[bold green]PR updated successfully![/bold green]")
    console.print(f"[dim]View at: {pr_info.url}[/dim]")


__all__ = ["plugin"]


# =============================================================================
# Plugin Registration
# =============================================================================

from gitweave.plugins.helpers import command_to_plugin

plugin = command_to_plugin(
    name="edit",
    description="Edit PR title or description",
    command_factory=lambda: edit_command,
)
