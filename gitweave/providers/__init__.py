"""Provider abstraction layer for multiple Git hosting providers.

This module provides the abstraction layer that allows GitWeave to work with
multiple Git hosting providers (GitHub, GitLab, Bitbucket, etc.) through a
unified interface.

Key Components:
    - ProviderPlugin: Protocol for provider plugins
    - ProviderOperationsProtocol: Protocol for provider operations
    - ProviderRegistry: Registry for managing providers
    - Data Protocols: PRInfoProtocol, PRReviewStatusProtocol, etc.

Architecture:
    The provider system uses Python's Protocol-based structural typing to define
    interfaces without requiring inheritance. Each provider implements the
    protocols and registers with the global registry.

    Provider detection works through URL pattern matching:
    1. Get repository's remote URL
    2. Match against registered provider URL patterns
    3. Return matching provider or fall back to default

Usage:
    >>> from gitweave.providers import (
    ...     get_provider_registry,
    ...     register_provider,
    ...     ProviderPlugin,
    ... )
    >>>
    >>> # Register a custom provider
    >>> class MyProvider:
    ...     @property
    ...     def name(self) -> str:
    ...         return "my-provider"
    ...     # ... implement other protocol methods
    ...
    >>> register_provider(MyProvider())
    >>>
    >>> # Auto-detect provider from URL
    >>> registry = get_provider_registry()
    >>> provider = registry.detect_from_url("git@github.com:org/repo.git")

Built-in Providers:
    The following providers are automatically registered on import:
    - github: GitHub (github.com, GitHub Enterprise)

    Future providers:
    - gitlab: GitLab (gitlab.com, self-hosted)
    - bitbucket: Bitbucket (bitbucket.org, Bitbucket Server)

Example: Creating a Custom Provider
    >>> from pathlib import Path
    >>> from gitweave.providers import ProviderPlugin, ProviderOperationsProtocol
    >>>
    >>> class CustomOperations:
    ...     def __init__(self, workspace_root: Path) -> None:
    ...         self.workspace_root = workspace_root
    ...         self.repos_dir = workspace_root / "repos"
    ...
    ...     def check_authenticated(self) -> bool:
    ...         return True  # Implement actual auth check
    ...
    ...     # ... implement other protocol methods
    ...
    >>> class CustomProvider:
    ...     @property
    ...     def name(self) -> str:
    ...         return "custom"
    ...
    ...     @property
    ...     def display_name(self) -> str:
    ...         return "Custom Provider"
    ...
    ...     @property
    ...     def url_patterns(self) -> list[str]:
    ...         return [r"custom\\.example\\.com"]
    ...
    ...     def create_operations(self, workspace_root: Path) -> CustomOperations:
    ...         return CustomOperations(workspace_root)
    ...
    ...     def get_cli_group(self):
    ...         return None
    ...
    ...     def initialize(self):
    ...         pass
    ...
    ...     def cleanup(self):
    ...         pass
"""

from __future__ import annotations

import logging

# Import protocols from base module
from gitweave.providers.base import (
    CheckRunProtocol,
    PRInfoProtocol,
    ProviderOperationsProtocol,
    ProviderPlugin,
    PRReviewStatusProtocol,
    ReviewInfoProtocol,
)

# Import registry components
from gitweave.providers.registry import (
    ProviderAlreadyRegisteredError,
    ProviderNotFoundError,
    ProviderRegistry,
    detect_provider_from_url,
    get_provider,
    get_provider_registry,
    register_provider,
)

logger = logging.getLogger(__name__)


def _register_builtin_providers() -> None:
    """Register built-in providers with the global registry.

    This function is called automatically on module import. It attempts to
    register all built-in providers (GitHub, GitLab, etc.) and logs any
    failures without raising exceptions.

    Currently supported:
        - GitHub (via gitweave.providers.github)

    Future support planned:
        - GitLab (via gitweave.providers.gitlab)
        - Bitbucket (via gitweave.providers.bitbucket)
    """
    registry = get_provider_registry()

    # Try to register GitHub provider
    # Note: The import is done dynamically to handle the case where the
    # GitHub provider module is not yet implemented (Phase 4 of migration)
    try:
        import importlib

        github_module = importlib.import_module("gitweave.providers.github")
        github_provider_cls = github_module.GitHubProvider
        if "github" not in registry:
            registry.register(github_provider_cls())
            logger.debug("Registered built-in GitHub provider")
    except (ImportError, ModuleNotFoundError):
        # GitHub provider module not yet implemented
        logger.debug("GitHub provider not available (not yet implemented)")
    except AttributeError:
        # GitHubProvider class not found in the module
        logger.warning("GitHubProvider class not found in gitweave.providers.github")
    except Exception as e:
        logger.warning("Failed to register GitHub provider: %s", e)

    # Future: GitLab provider
    # try:
    #     from gitweave.providers.gitlab import GitLabProvider
    #     if "gitlab" not in registry:
    #         registry.register(GitLabProvider())
    # except ImportError:
    #     pass

    # Future: Bitbucket provider
    # try:
    #     from gitweave.providers.bitbucket import BitbucketProvider
    #     if "bitbucket" not in registry:
    #         registry.register(BitbucketProvider())
    # except ImportError:
    #     pass

    # Set GitHub as default if available and no default set
    if registry.default is None and "github" in registry:
        registry.set_default("github")
        logger.debug("Set GitHub as default provider")


# Register built-in providers on module import
_register_builtin_providers()


# =============================================================================
# Module Exports
# =============================================================================

__all__ = [
    # Protocols
    "CheckRunProtocol",
    "PRInfoProtocol",
    "PRReviewStatusProtocol",
    "ProviderOperationsProtocol",
    "ProviderPlugin",
    "ReviewInfoProtocol",
    # Registry
    "ProviderAlreadyRegisteredError",
    "ProviderNotFoundError",
    "ProviderRegistry",
    # Convenience functions
    "detect_provider_from_url",
    "get_provider",
    "get_provider_registry",
    "register_provider",
]
