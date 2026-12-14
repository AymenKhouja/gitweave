"""Setup command for gitweave CLI.

This module provides ``gitweave setup``, which creates a workspace and clones
its repositories. It is not called ``init`` because ``git init`` must stay
plain git for ``alias git=gitweave``; ``setup`` works anywhere.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import click

from gitweave.cli.context import err_console
from gitweave.cli.helpers import (
    DEFAULT_REGISTRY_TEMPLATE,
    ConfigurationError,
    console,
    handle_repo_operation,
)
from gitweave.cli.progress import print_results_summary, repo_progress
from gitweave.core.config import ConfigManager
from gitweave.git.operations import GitOperations


@click.command(name="setup")
@click.option(
    "--workspace-dir",
    type=click.Path(),
    help="Workspace directory (default: current directory).",
)
@click.option(
    "--registry",
    type=click.Path(exists=True),
    help="Path to registry.yaml file to use.",
)
@click.option(
    "-y", "--yes",
    is_flag=True,
    help="Skip confirmation prompts.",
)
@click.pass_context
def setup(
    ctx: click.Context,
    workspace_dir: str | None,
    registry: str | None,
    yes: bool,
) -> None:
    """Set up a workspace: create it and clone its repositories.

    Clones every repository listed in .workspace/registry.yaml into repos/.
    With no registry yet, writes a template to fill in, then stops. Running
    it again clones only what is missing.

    \b
    Examples:
        gitweave setup
        gitweave setup --workspace-dir=~/my-workspace
        gitweave setup --registry=./registry.yaml
    """
    # Determine workspace directory
    if workspace_dir:
        workspace_path = Path(workspace_dir).expanduser().resolve()
    else:
        workspace_path = Path.cwd()

    console.print(f"\n[bold]Setting up workspace in:[/bold] {workspace_path}\n")

    workspace_config_dir = workspace_path / ".workspace"
    registry_dest = workspace_config_dir / "registry.yaml"
    # Only --registry can overwrite anything: ask before replacing a registry
    if registry and registry_dest.exists() and not yes:
        if not click.confirm(f"Replace the existing {registry_dest} with {registry}?"):
            console.print("[yellow]Aborted.[/yellow]")
            sys.exit(1)

    # Create directory structure
    try:
        workspace_path.mkdir(parents=True, exist_ok=True)
        workspace_config_dir.mkdir(exist_ok=True)
        repos_dir = workspace_path / "repos"
        repos_dir.mkdir(exist_ok=True)
    except OSError as e:
        err_console.print(f"[red]Error:[/red] Failed to create directories: {e}")
        sys.exit(1)

    # Handle registry.yaml
    if registry:
        # Copy provided registry
        registry_source = Path(registry).expanduser().resolve()
        try:
            shutil.copy(registry_source, registry_dest)
            console.print(f"[green]Copied registry from:[/green] {registry_source}")
        except OSError as e:
            err_console.print(f"[red]Error:[/red] Failed to copy registry: {e}")
            sys.exit(1)
    elif not registry_dest.exists():
        # Create template registry
        try:
            registry_dest.write_text(DEFAULT_REGISTRY_TEMPLATE)
        except OSError as e:
            err_console.print(f"[red]Error:[/red] Failed to create registry: {e}")
            sys.exit(1)
        # The template lists a placeholder repo: stop before cloning it
        console.print(f"[green]Wrote a template registry:[/green] {registry_dest}")
        console.print(
            "List your repositories in it, then run [bold]gitweave setup[/bold] again "
            "to clone them."
        )
        return
    else:
        console.print("[dim]Using existing registry.yaml[/dim]")

    console.print()

    # Load configuration
    try:
        config_manager = ConfigManager(workspace_path)
        config = config_manager.load_registry()
    except ConfigurationError as e:
        err_console.print(f"[red]Error:[/red] Failed to load configuration: {e}")
        console.print("[dim]Hint: Check .workspace/registry.yaml for errors.[/dim]")
        sys.exit(1)

    # Clone repositories
    if not config.repos:
        console.print("[yellow]No repositories defined in registry.yaml[/yellow]")
        console.print(
            "[dim]Add repositories to .workspace/registry.yaml and run "
            "'gitweave setup' again.[/dim]"
        )
        return

    count = len(config.repos)
    noun = "repository" if count == 1 else "repositories"
    console.print(f"[bold]Cloning {count} {noun}:[/bold]\n")

    git_ops = GitOperations(workspace_path)
    repo_names = list(config.repos.keys())

    with repo_progress(repo_names, console, "Cloning") as tracker:
        for repo_name in tracker:
            repo_config = config.repos[repo_name]
            repo_path = repos_dir / repo_name

            if repo_path.exists():
                # Check if it's already a git repo
                if (repo_path / ".git").exists():
                    tracker.mark_skipped("already exists")
                    continue
                # Directory exists but not a git repo - ask to remove
                elif yes:
                    try:
                        shutil.rmtree(repo_path)
                    except OSError as e:
                        tracker.mark_failure(f"could not remove existing directory: {e}")
                        continue
                else:
                    tracker.mark_failure("directory exists but is not a git repository")
                    continue

            def clone_operation() -> str:
                """Clone the repository.

                Returns:
                    "Cloned" on success.

                Raises:
                    GitError: If the repository already exists.
                """
                git_ops.clone_repo(repo_config.url, repo_name)
                return "Cloned"

            result = handle_repo_operation(repo_name, clone_operation)
            if result.success:
                tracker.mark_success(result.value or "Cloned")
            elif result.is_gitweave_error:
                # CloneError or other known errors
                if "already exists" in (result.error or "").lower():
                    tracker.mark_skipped("already exists")
                else:
                    tracker.mark_failure(result.error or "Unknown error")
            else:
                tracker.mark_failure(result.error or "Unknown error")

    # Summary
    print_results_summary(
        tracker.results,
        console,
        success_msg="Successfully cloned",
        failure_msg="Failed to clone",
        skipped_msg="Skipped",
    )

    console.print()
    if tracker.results.has_failures:
        console.print("[bold red]Workspace set up with errors:[/bold red] see the failures above.")
        sys.exit(1)
    console.print("[bold green]Workspace ready.[/bold green]")
    console.print("[dim]Use 'gitweave status' to see repository status.[/dim]")


__all__ = ["setup"]
