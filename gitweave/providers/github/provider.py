"""GitHub provider plugin.

This module defines the GitHubProvider class that implements the ProviderPlugin
protocol for GitHub. It provides provider identification, URL pattern matching,
factory methods for creating GitHub-specific operations, and a provider-scoped
plugin system.

The GitHub provider manages its own plugin system, allowing users to extend
PR commands with GitHub-specific functionality. Plugins are discovered from:
1. Built-in: gitweave/providers/github/plugins/pr_*.py
2. User: ~/.gitweave/plugins/github/pr_*.py
3. Env: GITWEAVE_PLUGIN_PATH/github/pr_*.py

Example:
    >>> from gitweave.providers.github import GitHubProvider
    >>> from gitweave.providers import register_provider
    >>>
    >>> provider = GitHubProvider()
    >>> register_provider(provider)
    >>>
    >>> # Create operations instance
    >>> ops = provider.create_operations(Path("/workspace"))
    >>> ops.check_authenticated()
    >>>
    >>> # Get PR commands with plugins
    >>> pr_group = provider.get_pr_commands()
    >>> "create" in pr_group.commands
    True
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

import click

if TYPE_CHECKING:
    from gitweave.core.config import WorkspaceConfig
    from gitweave.plugins import PluginRegistry
    from gitweave.providers.base import ProviderOperationsProtocol

# Module logger
logger = logging.getLogger(__name__)


def _get_builtin_commands() -> dict[str, click.Command]:
    """Get the built-in PR commands.

    Lazily imports commands from the plugins directory to avoid
    circular imports.

    Returns:
        Dictionary mapping command names to Click commands.
    """
    from gitweave.providers.github.plugins.pr_checks import checks_command
    from gitweave.providers.github.plugins.pr_create import create_command
    from gitweave.providers.github.plugins.pr_describe import describe_command
    from gitweave.providers.github.plugins.pr_edit import edit_command
    from gitweave.providers.github.plugins.pr_list import list_command
    from gitweave.providers.github.plugins.pr_merge import merge_command
    from gitweave.providers.github.plugins.pr_open import open_command
    from gitweave.providers.github.plugins.pr_review import review_tui_command
    from gitweave.providers.github.plugins.pr_review_status import review_status_command

    return {
        "create": create_command,
        "list": list_command,
        "merge": merge_command,
        "open": open_command,
        "checks": checks_command,
        "review-tui": review_tui_command,
        "review-status": review_status_command,
        "describe": describe_command,
        "edit": edit_command,
    }


class GitHubProvider:
    """GitHub provider plugin implementation.

    Implements the ProviderPlugin protocol for GitHub. This provider handles:
    - GitHub.com repositories
    - GitHub Enterprise repositories (github.*.com patterns)
    - Provider-scoped plugin system for PR commands

    The provider uses the `gh` CLI for all GitHub API operations, providing
    a consistent and well-tested interface for PR management.

    URL Patterns:
        The provider matches the following remote URL patterns:
        - git@github.com:owner/repo.git
        - https://github.com/owner/repo.git
        - GitHub Enterprise: github.*.com

    Plugin System:
        The provider manages its own plugin system. Plugins are discovered from:
        - Built-in: gitweave/providers/github/plugins/pr_*.py
        - User: ~/.gitweave/plugins/github/pr_*.py
        - Env: GITWEAVE_PLUGIN_PATH/github/pr_*.py

    Example:
        >>> provider = GitHubProvider()
        >>> print(provider.name)
        'github'
        >>> print(provider.display_name)
        'GitHub'
        >>>
        >>> # Load plugins and get PR commands
        >>> provider.load_plugins()
        >>> pr_group = provider.get_pr_commands()
    """

    def __init__(self) -> None:
        """Initialize the GitHub provider.

        Creates empty state for the plugin system. Plugins are loaded
        lazily when get_pr_commands() or load_plugins() is called.
        """
        self._plugin_registry: PluginRegistry | None = None
        self._pr_group: click.Group | None = None
        self._plugins_loaded: bool = False

    @property
    def name(self) -> str:
        """Provider identifier (lowercase, no spaces).

        Used as the key in the provider registry and in configuration.

        Returns:
            'github' as the provider identifier.
        """
        return "github"

    @property
    def display_name(self) -> str:
        """Human-readable provider name for display.

        Used in UI messages and documentation.

        Returns:
            'GitHub' as the human-readable name.
        """
        return "GitHub"

    @property
    def url_patterns(self) -> list[str]:
        """Regex patterns to match GitHub remote URLs.

        Used for auto-detection of provider from repository remote URLs.
        Patterns match both SSH and HTTPS formats, as well as GitHub
        Enterprise instances.

        Returns:
            List of regex pattern strings for GitHub URLs.
        """
        return [
            r"github\.com[:/]",  # Standard GitHub (SSH or HTTPS)
            r"git@github\.com:",  # SSH format explicitly
            r"https://github\.com/",  # HTTPS format explicitly
            r"github\.[^.]+\.[^.]+",  # GitHub Enterprise (github.company.com)
        ]

    def create_operations(self, workspace_root: Path) -> ProviderOperationsProtocol:
        """Create a GitHubOperations instance for this provider.

        Factory method that creates the GitHub-specific operations class.
        The returned instance implements ProviderOperationsProtocol.

        Args:
            workspace_root: Root directory of the workspace.

        Returns:
            GitHubOperations instance configured for the workspace.

        Example:
            >>> provider = GitHubProvider()
            >>> ops = provider.create_operations(Path("/workspace"))
            >>> isinstance(ops, ProviderOperationsProtocol)
            True
        """
        from gitweave.providers.github.operations import GitHubOperations

        return GitHubOperations(workspace_root)

    def get_cli_group(self) -> click.Group | None:
        """Get GitHub-specific CLI command group.

        Returns the PR command group containing all GitHub PR subcommands.
        This allows the provider to contribute its own CLI commands.

        Note:
            This method is maintained for backward compatibility.
            New code should use get_pr_commands() instead.

        Returns:
            Click command group with GitHub PR commands.
        """
        return self.get_pr_commands()

    def get_pr_commands(
        self,
        config: WorkspaceConfig | None = None,
        *,
        load_plugins: bool = True,
        use_cache: bool = True,
    ) -> click.Group:
        """Get PR command group with all registered plugins.

        Returns the Click command group containing all PR subcommands,
        including both built-in commands and loaded plugins.

        Args:
            config: Optional workspace configuration with plugin_paths.
            load_plugins: If True (default), discover and load third-party
                plugins. Set to False to only use built-in commands.
            use_cache: If True (default), cache and reuse the command group.
                Set to False to force recreation of the group.

        Returns:
            Click command group with PR commands and plugins.

        Example:
            >>> provider = GitHubProvider()
            >>> pr_group = provider.get_pr_commands()
            >>> "create" in pr_group.commands
            True
        """
        # Return cached group if available and caching is enabled
        if use_cache and self._pr_group is not None:
            # If plugins weren't loaded before but are requested now, load them
            if load_plugins and not self._plugins_loaded:
                self._discover_and_register_plugins(self._pr_group, config)
                self._plugins_loaded = True
            return self._pr_group

        # Create fresh group
        group = self._create_base_pr_group()

        # Load plugins if requested
        if load_plugins:
            self._discover_and_register_plugins(group, config)
            self._plugins_loaded = True
        else:
            self._plugins_loaded = False

        # Cache the group if caching is enabled
        if use_cache:
            self._pr_group = group

        return group

    def _create_base_pr_group(self) -> click.Group:
        """Create the base PR command group with built-in commands only.

        Returns:
            Click group with built-in PR commands registered.
        """
        builtin_commands = _get_builtin_commands()

        @click.group(name="pr")
        def pr_group() -> None:
            """GitHub pull request commands.

            Manage pull requests across multiple repositories with automatic
            cross-linking and dependency-aware operations.

            Third-party plugins can extend this command group by placing
            plugin files in ~/.gitweave/plugins/github/.
            """
            pass

        # Register all built-in commands
        for name, command in builtin_commands.items():
            pr_group.add_command(command, name=name)

        return pr_group

    def _discover_and_register_plugins(
        self,
        group: click.Group,
        config: WorkspaceConfig | None = None,
    ) -> list[str]:
        """Discover third-party plugins and register them with the command group.

        This function discovers plugins from provider-specific plugin
        directories, then registers their commands with the PR group.

        Args:
            group: The Click command group to register plugins with.
            config: Optional workspace configuration with plugin_paths.

        Returns:
            List of registered plugin names.

        Note:
            Plugin names that conflict with built-in commands are skipped
            with a warning logged.
        """
        from gitweave.plugins import ProviderPluginLoader

        builtin_commands = _get_builtin_commands()

        loader = ProviderPluginLoader(
            provider_name="github",
            config=config,
            include_builtin=False,  # We already have built-in commands
            include_builtin_provider=False,
        )

        plugins = loader.discover()
        registered: list[str] = []

        for plugin in plugins:
            plugin_name = plugin.name

            # Check for conflict with built-in commands
            if plugin_name in builtin_commands:
                logger.warning(
                    "GitHub plugin '%s' conflicts with built-in command. Skipping.",
                    plugin_name,
                )
                continue

            # Check for conflict with already-registered plugins
            if plugin_name in group.commands:
                logger.warning(
                    "GitHub plugin '%s' conflicts with already-registered command. Skipping.",
                    plugin_name,
                )
                continue

            try:
                command = plugin.create_command()
                group.add_command(command, name=plugin_name)
                registered.append(plugin_name)
                logger.debug("Registered GitHub plugin command: %s", plugin_name)

                # Also register with our plugin registry
                if self._plugin_registry is not None:
                    self._plugin_registry.register(plugin)

            except Exception as e:
                logger.error(
                    "Failed to create command for GitHub plugin '%s': %s",
                    plugin_name,
                    e,
                )

        if registered:
            logger.info(
                "Loaded %d GitHub PR plugin(s): %s",
                len(registered),
                ", ".join(registered),
            )

        return registered

    def load_plugins(
        self,
        plugin_paths: list[Path] | None = None,
        config: WorkspaceConfig | None = None,
    ) -> None:
        """Load plugins for this provider from default and custom paths.

        Discovers and loads plugins from:
        1. Built-in: gitweave/providers/github/plugins/commands/
        2. User: ~/.gitweave/providers/github/plugins/
        3. Env: GITWEAVE_PLUGIN_PATH/github/
        4. Custom paths provided as argument

        Args:
            plugin_paths: Optional additional paths to search for plugins.
            config: Optional workspace configuration with plugin_paths.

        Example:
            >>> provider = GitHubProvider()
            >>> provider.load_plugins()  # Load from default paths
            >>> provider.load_plugins([Path("/custom/plugins")])  # Add custom path
        """
        from gitweave.plugins import PluginRegistry, ProviderPluginLoader

        # Ensure we have a registry
        if self._plugin_registry is None:
            self._plugin_registry = PluginRegistry()

        # Create loader with optional custom paths
        loader = ProviderPluginLoader(
            provider_name="github",
            config=config,
            include_builtin=True,
            include_builtin_provider=True,
        )

        # Add custom paths if provided
        if plugin_paths:
            for path in plugin_paths:
                if path.is_dir() and path not in loader.plugins_dirs:
                    loader.plugins_dirs.append(path)

        # Discover and register plugins with our registry
        plugins = loader.discover()
        for plugin in plugins:
            try:
                self._plugin_registry.register(plugin)
            except Exception as e:
                logger.error("Failed to register plugin '%s': %s", plugin.name, e)

        self._plugins_loaded = True

        # Invalidate cached PR group so it gets rebuilt with new plugins
        self._pr_group = None

    def get_plugin_registry(self) -> PluginRegistry:
        """Get this provider's plugin registry.

        Returns the plugin registry containing all registered plugins.

        Returns:
            The PluginRegistry instance.

        Example:
            >>> provider = GitHubProvider()
            >>> provider.load_plugins()
            >>> registry = provider.get_plugin_registry()
            >>> len(registry) > 0
            True
        """
        from gitweave.plugins import PluginRegistry

        if self._plugin_registry is None:
            self._plugin_registry = PluginRegistry()

        return self._plugin_registry

    def get_loaded_plugins(self) -> list[str]:
        """Get the names of currently loaded third-party plugins.

        Returns:
            List of plugin names that are registered (not including built-ins).
        """
        if self._pr_group is None:
            return []

        builtin_names = set(_get_builtin_commands().keys())
        return [
            name
            for name in self._pr_group.commands.keys()
            if name not in builtin_names
        ]

    def reset_plugin_cache(self) -> None:
        """Reset the cached PR group and plugin state.

        Call this function to force recreation of the PR group on the next
        call to get_pr_commands(). Useful for testing or when plugin
        directories have changed.
        """
        self._pr_group = None
        self._plugins_loaded = False
        if self._plugin_registry is not None:
            self._plugin_registry.clear()
            self._plugin_registry = None

    def initialize(self) -> None:
        """Initialize the provider plugin.

        Called when the provider is registered with the registry.
        For GitHub, this is a no-op as the gh CLI handles its own
        initialization and authentication.
        """
        pass

    def cleanup(self) -> None:
        """Clean up provider resources.

        Called when the provider is unregistered or the application exits.
        Cleans up the plugin registry and cached state.
        """
        self.reset_plugin_cache()


__all__ = ["GitHubProvider"]
