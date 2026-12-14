"""Context utilities for CLI commands.

This module provides the pass_context decorator and WorkspaceContext class
for use by CLI commands and plugins. It's separated from __init__.py to
avoid circular import issues when plugins need access to the context.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import click
from rich.console import Console

from gitweave.core.config import ConfigManager, WorkspaceConfig
from gitweave.core.protocols import GitHubOperationsProtocol, GitOperationsProtocol
from gitweave.git.operations import GitOperations
from gitweave.providers.github import GitHubOperations

if TYPE_CHECKING:
    from pathlib import Path

    from gitweave.providers.base import ProviderOperationsProtocol, ProviderPlugin

# Initialize Rich console for beautiful output
console = Console()
# For messages that must stay off stdout when it is piped
err_console = Console(stderr=True)

# Module logger
logger = logging.getLogger(__name__)


class WorkspaceContext:
    """Shared context for CLI commands.

    This class holds shared state and configuration that can be passed
    between commands in the CLI hierarchy. It provides lazy-loaded access
    to configuration, git operations, and provider operations.

    The class supports dependency injection for testing by allowing direct
    assignment to the internal `_git_ops`, `_github_ops`, `_provider`, and
    `_provider_ops` attributes. The properties return protocol types to
    enable easier mocking and alternative implementations.

    Provider Support:
        The context now supports multiple Git hosting providers (GitHub, GitLab,
        Bitbucket, etc.) through the provider abstraction layer. The active
        provider is auto-detected from repository remote URLs, with GitHub as
        the default fallback.

    Attributes:
        workspace_root: The root directory of the workspace (set after initialize()).
        verbose: Whether verbose output is enabled.
        debug: Whether debug mode is enabled (shows local variables in tracebacks).
        console: Rich console instance for formatted output.

    Example:
        >>> # For testing, inject mock implementations directly
        >>> ctx = WorkspaceContext(verbose=False)
        >>> ctx._git_ops = MockGitOperations()  # Inject mock for testing
        >>> ctx._provider_ops = MockProviderOperations()  # Inject mock for testing
        >>>
        >>> # Use provider-agnostic operations
        >>> pr_info = ctx.provider_ops.create_pr("my-repo", "Title", "Body")
    """

    def __init__(self, verbose: bool = False, debug: bool = False) -> None:
        """Initialize the workspace context.

        Args:
            verbose: Enable verbose output mode.
            debug: Enable debug mode with detailed tracebacks.
        """
        self.workspace_root: Path | None = None
        self.verbose = verbose
        self.debug = debug
        self.console = console
        self._config_manager: ConfigManager | None = None
        self._config: WorkspaceConfig | None = None
        self._git_ops: GitOperationsProtocol | None = None
        self._github_ops: GitHubOperationsProtocol | None = None
        # Provider abstraction layer
        self._provider: ProviderPlugin | None = None
        self._provider_ops: ProviderOperationsProtocol | None = None

    @property
    def config_manager(self) -> ConfigManager:
        """Get the configuration manager, initializing if needed.

        Returns:
            ConfigManager instance.

        Raises:
            WorkspaceNotFoundError: If no workspace is found.
        """
        if self._config_manager is None:
            if self.workspace_root:
                self._config_manager = ConfigManager(self.workspace_root)
            else:
                self._config_manager = ConfigManager()
                self.workspace_root = self._config_manager.workspace_root
        return self._config_manager

    @property
    def config(self) -> WorkspaceConfig:
        """Get workspace configuration, loading if needed.

        Returns:
            WorkspaceConfig instance.

        Raises:
            WorkspaceNotFoundError: If no workspace is found.
            ConfigurationError: If configuration is invalid.
        """
        if self._config is None:
            self._config = self.config_manager.load_registry()
        return self._config

    @property
    def git_ops(self) -> GitOperationsProtocol:
        """Get git operations instance, initializing if needed.

        Returns:
            An implementation of GitOperationsProtocol (default: GitOperations).

        Raises:
            WorkspaceNotFoundError: If no workspace is found.
        """
        if self._git_ops is None:
            # GitOperations satisfies GitOperationsProtocol (verified at runtime)
            git_ops: GitOperationsProtocol = GitOperations(
                self.config_manager.workspace_root
            )
            self._git_ops = git_ops
        return self._git_ops

    @property
    def provider(self) -> ProviderPlugin:
        """Get active provider (auto-detected or configured).

        The provider is auto-detected from the first repository's remote URL.
        If detection fails, GitHub is used as the default fallback.

        Returns:
            The active ProviderPlugin instance.

        Raises:
            WorkspaceNotFoundError: If no workspace is found.

        Example:
            >>> ctx = WorkspaceContext()
            >>> ctx.initialize()
            >>> print(ctx.provider.display_name)
            'GitHub'
        """
        if self._provider is None:
            self._provider = self._detect_provider()
        return self._provider

    @property
    def provider_ops(self) -> ProviderOperationsProtocol:
        """Get provider operations instance.

        Returns an operations instance for the active provider. This is the
        provider-agnostic way to perform PR/MR operations.

        Returns:
            ProviderOperationsProtocol implementation for the active provider.

        Raises:
            WorkspaceNotFoundError: If no workspace is found.

        Example:
            >>> ctx = WorkspaceContext()
            >>> ctx.initialize()
            >>> pr = ctx.provider_ops.create_pr("my-repo", "Title", "Description")
            >>> print(pr.url)
        """
        if self._provider_ops is None:
            self._provider_ops = self.provider.create_operations(
                self.config_manager.workspace_root
            )
        return self._provider_ops

    @property
    def github_ops(self) -> GitHubOperationsProtocol:
        """Get GitHub operations instance, initializing if needed.

        Note:
            This property is maintained for backward compatibility. New code
            should use `provider_ops` instead for provider-agnostic operations.

        Returns:
            An implementation of GitHubOperationsProtocol.

        Raises:
            WorkspaceNotFoundError: If no workspace is found.
        """
        if self._github_ops is None:
            # Try to use provider_ops if it's GitHub-compatible
            # Otherwise fall back to direct GitHubOperations
            if self._provider is not None and self._provider.name == "github":
                # Cast provider_ops to GitHubOperationsProtocol for backward compat
                # This works because GitHubOperations implements both protocols
                self._github_ops = self.provider_ops  # type: ignore[assignment]
            else:
                # Direct GitHub operations for backward compatibility
                github_ops: GitHubOperationsProtocol = GitHubOperations(
                    self.config_manager.workspace_root
                )
                self._github_ops = github_ops
        return self._github_ops

    def _detect_provider(self) -> ProviderPlugin:
        """Auto-detect provider from workspace repositories.

        Examines the first repository's remote URL to determine which
        provider to use. Falls back to GitHub if detection fails.

        Returns:
            The detected ProviderPlugin, or GitHub as fallback.
        """
        from gitweave.providers import get_provider_registry

        registry = get_provider_registry()

        # Try to detect from first repo's remote URL
        if self._config is not None:
            repos = list(self._config.repos.keys())
            if repos:
                detected = registry.detect_from_repo(
                    self.config_manager.workspace_root,
                    repos[0],
                )
                if detected:
                    logger.debug(
                        "Auto-detected provider '%s' from repo '%s'",
                        detected.name,
                        repos[0],
                    )
                    return detected

        # Fall back to default provider (GitHub)
        default = registry.default
        if default:
            logger.debug("Using default provider: %s", default.name)
            return default

        # Absolute fallback: get GitHub explicitly
        logger.debug("Falling back to GitHub provider")
        return registry.get("github")

    def initialize(self) -> None:
        """Initialize workspace context by finding workspace root.

        This method should be called by commands that require an existing
        workspace. It will find the workspace root and load configuration.

        Raises:
            WorkspaceNotFoundError: If workspace is not found.
        """
        # This will find the workspace root or raise WorkspaceNotFoundError
        _ = self.config_manager


# Keep GitWeaveContext as alias for backwards compatibility with existing commands
GitWeaveContext = WorkspaceContext

# Create the pass_context decorator
pass_context = click.make_pass_decorator(WorkspaceContext, ensure=True)


__all__ = [
    "GitWeaveContext",
    "WorkspaceContext",
    "console",
    "pass_context",
]
