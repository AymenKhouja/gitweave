"""PR command router - delegates to active provider.

This module provides a dynamic PR command group that routes commands to
the active provider (GitHub, GitLab, etc.). Commands are loaded from the
provider's plugin system at runtime.

Architecture:
    The pr_router acts as a thin wrapper that:
    1. Detects the active provider from workspace configuration
    2. Loads the provider's PR command group
    3. Dynamically registers provider commands with the CLI

    This allows different providers to contribute their own PR commands
    while maintaining a consistent CLI interface.

Example:
    # In cli/__init__.py:
    from gitweave.cli.pr_router import pr_group
    cli.add_command(pr_group, name="pr")

    # User runs:
    $ gitweave pr create  # Routes to GitHubProvider.get_pr_commands()["create"]
"""

from __future__ import annotations

import logging

import click

from gitweave.cli.context import WorkspaceContext

# Module logger
logger = logging.getLogger(__name__)


class PRCommandGroup(click.Group):
    """Dynamic Click command group that routes to the active provider.

    This custom Group subclass lazily loads commands from the active provider
    when they are invoked. This allows the CLI to show all available commands
    while deferring provider detection until a command is actually run.

    The group caches commands after first load for performance.
    """

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Initialize the PR command group."""
        super().__init__(*args, **kwargs)
        self._commands_loaded: bool = False
        self._cached_commands: dict[str, click.Command] = {}

    def list_commands(self, ctx: click.Context) -> list[str]:
        """List all available PR commands.

        Loads commands from the active provider if not already loaded.

        Args:
            ctx: Click context.

        Returns:
            Sorted list of command names.
        """
        self._ensure_commands_loaded(ctx)
        return sorted(self._cached_commands.keys())

    def get_command(self, ctx: click.Context, cmd_name: str) -> click.Command | None:
        """Get a PR command by name.

        Loads commands from the active provider if not already loaded.

        Args:
            ctx: Click context.
            cmd_name: Name of the command to retrieve.

        Returns:
            The Click command, or None if not found.
        """
        self._ensure_commands_loaded(ctx)
        return self._cached_commands.get(cmd_name)

    def _ensure_commands_loaded(self, ctx: click.Context) -> None:
        """Ensure provider commands are loaded into the cache.

        Args:
            ctx: Click context.
        """
        if self._commands_loaded:
            return

        try:
            self._load_provider_commands(ctx)
        except Exception as e:
            logger.debug("Failed to load provider commands: %s", e)
            # Continue with empty commands - help will still work

        self._commands_loaded = True

    def _load_provider_commands(self, ctx: click.Context) -> None:
        """Load commands from the active provider.

        Args:
            ctx: Click context containing WorkspaceContext.
        """
        # Get workspace context
        workspace_ctx = ctx.ensure_object(WorkspaceContext)

        try:
            # Initialize workspace to detect provider
            workspace_ctx.initialize()
        except Exception as e:
            logger.debug("Workspace not initialized: %s", e)
            # Fall back to default provider commands
            self._load_default_provider_commands()
            return

        # Get provider's PR commands
        try:
            provider = workspace_ctx.provider
            provider_pr_group = provider.get_pr_commands()

            # Copy commands from provider's group to our cache
            for name, cmd in provider_pr_group.commands.items():
                self._cached_commands[name] = cmd

            logger.debug(
                "Loaded %d PR commands from %s provider",
                len(self._cached_commands),
                provider.name,
            )
        except Exception as e:
            logger.warning("Failed to load provider commands: %s", e)
            self._load_default_provider_commands()

    def _load_default_provider_commands(self) -> None:
        """Load commands from the default (GitHub) provider."""
        try:
            from gitweave.providers import get_provider_registry

            registry = get_provider_registry()
            default_provider = registry.default

            if default_provider:
                provider_pr_group = default_provider.get_pr_commands()
                for name, cmd in provider_pr_group.commands.items():
                    self._cached_commands[name] = cmd

                logger.debug(
                    "Loaded %d default PR commands from %s",
                    len(self._cached_commands),
                    default_provider.name,
                )
        except Exception as e:
            logger.warning("Failed to load default provider commands: %s", e)


@click.group(name="pr", cls=PRCommandGroup, invoke_without_command=True)
@click.pass_context
def pr_group(ctx: click.Context) -> None:
    """Manage pull/merge requests across repositories.

    Commands come from the active provider (currently GitHub), detected
    from the repositories' remote URLs.

    PRs are created and merged in dependency order, and each PR links to
    the related PRs in the other repos.

    \b
    Commands:
        create        Create PRs in all modified repositories
        list          List open PRs across all repositories
        edit          Edit an existing pull request
        describe      Prepare diff + commits for an AI tool to describe
        review-status Show unified review status for all PRs
        checks        Show CI/CD check status for all PRs
        merge         Merge PRs in dependency order with validation
        open          Open related PRs in browser tabs
        review-tui    (Experimental) Interactive TUI for reviewing PRs

    \b
    Examples:
        gitweave pr create

        gitweave pr create --title "Add auth" --body "Implements PROJ-123"

        gitweave pr list

        gitweave pr merge --auto
    """
    workspace_ctx: WorkspaceContext = ctx.ensure_object(WorkspaceContext)

    # Try to initialize, but don't fail if not in workspace
    # (allows gitweave pr --help to work anywhere)
    try:
        workspace_ctx.initialize()
    except Exception:
        pass

    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


__all__ = ["PRCommandGroup", "pr_group"]
