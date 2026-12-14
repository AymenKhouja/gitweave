"""Base protocol and types for PR command plugins.

This module defines the PRCommandPlugin protocol that all PR command
plugins must implement. It also provides base types and exceptions
used throughout the plugin system.

Example:
    >>> from gitweave.plugins.base import PRCommandPlugin
    >>>
    >>> class MyPlugin(PRCommandPlugin):
    ...     @property
    ...     def name(self) -> str:
    ...         return "my-command"
    ...
    ...     @property
    ...     def description(self) -> str:
    ...         return "My custom PR command"
    ...
    ...     def create_command(self) -> click.Command:
    ...         @click.command()
    ...         def my_command_cmd():
    ...             pass
    ...         return my_command_cmd
"""

from __future__ import annotations

from abc import abstractmethod
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol, runtime_checkable

import click

if TYPE_CHECKING:
    from gitweave.cli import WorkspaceContext
    from gitweave.core.protocols import GitHubOperationsProtocol, GitOperationsProtocol


# =============================================================================
# Exceptions
# =============================================================================


class PluginError(Exception):
    """Base exception for plugin-related errors.

    Attributes:
        message: Human-readable error message.
        plugin_name: Optional name of the plugin that caused the error.
    """

    def __init__(self, message: str, plugin_name: str | None = None) -> None:
        """Initialize the plugin error.

        Args:
            message: Error description.
            plugin_name: Name of the plugin that caused the error.
        """
        self.message = message
        self.plugin_name = plugin_name
        super().__init__(message)

    def __str__(self) -> str:
        """Format error with plugin context if available."""
        if self.plugin_name:
            return f"[{self.plugin_name}] {self.message}"
        return self.message


class PluginLoadError(PluginError):
    """Raised when a plugin fails to load.

    This error occurs during plugin discovery or module import.
    """

    def __init__(
        self,
        message: str,
        plugin_name: str | None = None,
        cause: Exception | None = None,
    ) -> None:
        """Initialize the load error.

        Args:
            message: Error description.
            plugin_name: Name of the plugin that failed to load.
            cause: The underlying exception that caused the load failure.
        """
        super().__init__(message, plugin_name)
        self.__cause__ = cause


class PluginInitializationError(PluginError):
    """Raised when a plugin fails to initialize.

    This error occurs during plugin initialization, typically in the
    `initialize` lifecycle hook.
    """

    pass


class PluginNotFoundError(PluginError):
    """Raised when a requested plugin is not found in the registry."""

    def __init__(self, plugin_name: str) -> None:
        """Initialize the not found error.

        Args:
            plugin_name: Name of the plugin that was not found.
        """
        super().__init__(f"Plugin '{plugin_name}' not found", plugin_name)


# =============================================================================
# Plugin Context
# =============================================================================


@dataclass
class PluginContext:
    """Context provided to plugins during initialization and execution.

    This context provides plugins with access to workspace configuration,
    git operations, and GitHub operations. It enables plugins to interact
    with the workspace without needing to create their own instances.

    Attributes:
        workspace_context: The CLI workspace context with config and operations.
        console: Rich console for formatted output.
        verbose: Whether verbose mode is enabled.
        debug: Whether debug mode is enabled.
        extra: Additional context data that can be passed to plugins.

    Example:
        >>> ctx = PluginContext(workspace_context=workspace_ctx)
        >>> plugin.initialize(ctx)
        >>> # Plugin can now use ctx.workspace_context.git_ops
    """

    workspace_context: WorkspaceContext
    verbose: bool = False
    debug: bool = False
    extra: dict[str, object] = field(default_factory=dict)

    @property
    def git_ops(self) -> GitOperationsProtocol:
        """Get git operations from workspace context.

        Returns:
            Git operations instance for repository operations.
        """
        return self.workspace_context.git_ops

    @property
    def github_ops(self) -> GitHubOperationsProtocol:
        """Get GitHub operations from workspace context.

        Returns:
            GitHub operations instance for PR operations.
        """
        return self.workspace_context.github_ops


# =============================================================================
# Plugin Protocol
# =============================================================================


@runtime_checkable
class PRCommandPlugin(Protocol):
    """Protocol defining the interface for PR command plugins.

    All PR command plugins must implement this protocol. The protocol
    defines the required properties and methods for a plugin to be
    discovered, loaded, and executed by the plugin system.

    Properties:
        name: Unique identifier for the command (used in CLI as `gitweave pr <name>`).
        description: Short description shown in help text.

    Methods:
        create_command: Returns the Click command object for this plugin.
        initialize: Called when the plugin is loaded (optional).
        cleanup: Called when the plugin is unloaded (optional).

    Example:
        >>> class ReviewPlugin(PRCommandPlugin):
        ...     @property
        ...     def name(self) -> str:
        ...         return "review"
        ...
        ...     @property
        ...     def description(self) -> str:
        ...         return "Review pull requests interactively"
        ...
        ...     def create_command(self) -> click.Command:
        ...         @click.command()
        ...         def review_cmd():
        ...             print("Reviewing PRs...")
        ...         return review_cmd
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Get the unique command name.

        This name is used to register the command with the CLI as
        `gitweave pr <name>`. It should be lowercase, hyphen-separated,
        and unique among all plugins.

        Returns:
            The command name (e.g., "create", "review-status").
        """
        ...

    @property
    @abstractmethod
    def description(self) -> str:
        """Get the command description.

        This description is shown in the help text for the `gitweave pr`
        command group and in the command's own help.

        Returns:
            Short description of what the command does.
        """
        ...

    @abstractmethod
    def create_command(self) -> click.Command:
        """Create and return the Click command for this plugin.

        This method is called by the plugin loader to get the Click
        command object that will be registered with the CLI. The
        returned command should be fully configured with options,
        arguments, and the command callback.

        Returns:
            A configured Click command object.

        Example:
            >>> def create_command(self) -> click.Command:
            ...     @click.command(name=self.name)
            ...     @click.option("--verbose", "-v", is_flag=True)
            ...     def my_cmd(verbose: bool) -> None:
            ...         if verbose:
            ...             print("Verbose mode")
            ...     return my_cmd
        """
        ...

    def initialize(self, ctx: PluginContext) -> None:
        """Initialize the plugin with context.

        This method is called once when the plugin is loaded. Plugins
        can use this to perform one-time setup, validate configuration,
        or store references to shared resources.

        The default implementation does nothing.

        Args:
            ctx: Plugin context with workspace and operations.

        Raises:
            PluginInitializationError: If initialization fails.
        """
        ...

    def cleanup(self) -> None:
        """Clean up plugin resources.

        This method is called when the plugin is being unloaded or
        when the application is shutting down. Plugins should release
        any resources they acquired during initialization.

        The default implementation does nothing.
        """
        ...


# =============================================================================
# Base Implementation
# =============================================================================


class BasePRCommandPlugin:
    """Base implementation of PRCommandPlugin with default lifecycle methods.

    This class provides a convenient base for implementing PR command plugins.
    It implements the lifecycle methods (initialize, cleanup) as no-ops,
    so subclasses only need to implement name, description, and create_command.

    Attributes:
        _context: The plugin context, set during initialization.

    Example:
        >>> class MyPlugin(BasePRCommandPlugin):
        ...     @property
        ...     def name(self) -> str:
        ...         return "my-plugin"
        ...
        ...     @property
        ...     def description(self) -> str:
        ...         return "My custom plugin"
        ...
        ...     def create_command(self) -> click.Command:
        ...         @click.command()
        ...         def my_cmd():
        ...             pass
        ...         return my_cmd
    """

    _context: PluginContext | None = None

    @property
    def context(self) -> PluginContext:
        """Get the plugin context.

        Returns:
            The plugin context set during initialization.

        Raises:
            RuntimeError: If the plugin has not been initialized.
        """
        if self._context is None:
            raise RuntimeError(
                f"Plugin '{self.name}' has not been initialized. "
                "Call initialize() first."
            )
        return self._context

    @property
    @abstractmethod
    def name(self) -> str:
        """Get the unique command name."""
        ...

    @property
    @abstractmethod
    def description(self) -> str:
        """Get the command description."""
        ...

    @abstractmethod
    def create_command(self) -> click.Command:
        """Create and return the Click command."""
        ...

    def initialize(self, ctx: PluginContext) -> None:
        """Initialize the plugin with context.

        Stores the context for use by the command.

        Args:
            ctx: Plugin context with workspace and operations.
        """
        self._context = ctx

    def cleanup(self) -> None:
        """Clean up plugin resources.

        Clears the stored context.
        """
        self._context = None


__all__ = [
    "BasePRCommandPlugin",
    "PRCommandPlugin",
    "PluginContext",
    "PluginError",
    "PluginInitializationError",
    "PluginLoadError",
    "PluginNotFoundError",
]
