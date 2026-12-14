"""Provider registry and auto-detection.

This module provides the ProviderRegistry class for managing Git hosting provider
plugins. It supports:
- Singleton pattern for global registry access
- Provider registration and retrieval by name
- Auto-detection of provider from remote URL patterns
- Auto-detection from repository remote configuration
- Default provider configuration

Example:
    >>> from gitweave.providers.registry import get_provider_registry, register_provider
    >>>
    >>> # Register a provider
    >>> register_provider(MyGitLabProvider())
    >>>
    >>> # Get registry and use it
    >>> registry = get_provider_registry()
    >>> provider = registry.detect_from_url("git@gitlab.com:org/repo.git")
    >>> if provider:
    ...     ops = provider.create_operations(workspace_root)
"""

from __future__ import annotations

import logging
import re
import threading
from collections.abc import Iterator
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

    from gitweave.providers.base import ProviderPlugin

logger = logging.getLogger(__name__)


class ProviderNotFoundError(KeyError):
    """Raised when a requested provider is not found in the registry.

    Attributes:
        provider_name: The name of the provider that was not found.
        available: List of available provider names.
    """

    def __init__(self, provider_name: str, available: list[str] | None = None) -> None:
        """Initialize the error.

        Args:
            provider_name: Name of the provider that was not found.
            available: List of available provider names for error message.
        """
        self.provider_name = provider_name
        self.available = available or []

        message = f"Provider '{provider_name}' not found"
        if self.available:
            message += f". Available providers: {', '.join(sorted(self.available))}"

        super().__init__(message)


class ProviderAlreadyRegisteredError(ValueError):
    """Raised when attempting to register a provider that already exists.

    Attributes:
        provider_name: The name of the provider that was already registered.
    """

    def __init__(self, provider_name: str) -> None:
        """Initialize the error.

        Args:
            provider_name: Name of the provider that was already registered.
        """
        self.provider_name = provider_name
        super().__init__(
            f"Provider '{provider_name}' is already registered. "
            "Use force=True to replace it."
        )


class ProviderRegistry:
    """Registry for Git hosting provider plugins with auto-detection.

    The registry maintains a collection of provider plugins and provides
    methods for registration, retrieval, and auto-detection based on
    repository remote URLs.

    This class implements the singleton pattern. Use get_instance() or
    the module-level get_provider_registry() function to access the
    global registry instance.

    Attributes:
        _providers: Dictionary mapping provider names to plugin instances.
        _default_provider: Name of the default provider, if set.

    Thread Safety:
        The registry uses a lock for thread-safe registration and access.

    Example:
        >>> registry = ProviderRegistry.get_instance()
        >>> registry.register(GitHubProvider())
        >>> registry.set_default("github")
        >>>
        >>> # Auto-detect from URL
        >>> provider = registry.detect_from_url("git@github.com:org/repo.git")
        >>> print(provider.display_name)  # "GitHub"
    """

    _instance: ProviderRegistry | None = None
    _lock: threading.Lock = threading.Lock()

    def __init__(self) -> None:
        """Initialize an empty provider registry.

        Note: Use get_instance() for the singleton. Direct instantiation
        is allowed for testing purposes.
        """
        self._providers: dict[str, ProviderPlugin] = {}
        self._default_provider: str | None = None
        self._instance_lock = threading.Lock()

    @classmethod
    def get_instance(cls) -> ProviderRegistry:
        """Get the singleton registry instance.

        Thread-safe method to get or create the global registry instance.

        Returns:
            The global ProviderRegistry instance.

        Example:
            >>> registry = ProviderRegistry.get_instance()
            >>> # Same instance every time
            >>> registry is ProviderRegistry.get_instance()
            True
        """
        if cls._instance is None:
            with cls._lock:
                # Double-check locking pattern
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    @classmethod
    def reset_instance(cls) -> None:
        """Reset the singleton instance (for testing only).

        Warning: This method is intended for testing purposes only.
        Using it in production code may cause inconsistent state.
        """
        with cls._lock:
            if cls._instance is not None:
                # Clean up existing providers
                for provider in cls._instance._providers.values():
                    try:
                        provider.cleanup()
                    except Exception as e:
                        logger.warning("Error during provider cleanup: %s", e)
                cls._instance = None

    def register(
        self,
        provider: ProviderPlugin,
        force: bool = False,
    ) -> None:
        """Register a provider plugin.

        Args:
            provider: The provider plugin to register.
            force: If True, replace existing provider with same name.
                Default: False.

        Raises:
            ProviderAlreadyRegisteredError: If provider name already exists
                and force is False.

        Example:
            >>> registry.register(GitHubProvider())
            >>> registry.register(GitLabProvider())
            >>> print(registry.names)
            ['github', 'gitlab']
        """
        with self._instance_lock:
            name = provider.name

            if name in self._providers and not force:
                raise ProviderAlreadyRegisteredError(name)

            # Clean up existing provider if replacing
            if name in self._providers:
                try:
                    self._providers[name].cleanup()
                except Exception as e:
                    logger.warning("Error during provider cleanup for '%s': %s", name, e)

            self._providers[name] = provider

            # Initialize the new provider
            try:
                provider.initialize()
            except Exception as e:
                logger.warning("Error during provider initialization for '%s': %s", name, e)
                # Still register the provider, but log the error

            logger.debug("Registered provider: %s (%s)", name, provider.display_name)

    def unregister(self, name: str) -> ProviderPlugin | None:
        """Unregister a provider by name.

        Args:
            name: The provider name to unregister.

        Returns:
            The unregistered provider, or None if not found.

        Example:
            >>> provider = registry.unregister("github")
            >>> print(provider.display_name if provider else "Not found")
        """
        with self._instance_lock:
            provider = self._providers.pop(name, None)

            if provider:
                try:
                    provider.cleanup()
                except Exception as e:
                    logger.warning("Error during provider cleanup for '%s': %s", name, e)

                # Clear default if this was the default provider
                if self._default_provider == name:
                    self._default_provider = None

                logger.debug("Unregistered provider: %s", name)

            return provider

    def get(self, name: str) -> ProviderPlugin:
        """Get a provider by name.

        Args:
            name: The provider name to retrieve.

        Returns:
            The provider plugin instance.

        Raises:
            ProviderNotFoundError: If the provider is not registered.

        Example:
            >>> provider = registry.get("github")
            >>> print(provider.display_name)
            'GitHub'
        """
        with self._instance_lock:
            if name not in self._providers:
                raise ProviderNotFoundError(name, list(self._providers.keys()))
            return self._providers[name]

    def get_or_none(self, name: str) -> ProviderPlugin | None:
        """Get a provider by name, returning None if not found.

        Args:
            name: The provider name to retrieve.

        Returns:
            The provider plugin instance, or None if not found.

        Example:
            >>> provider = registry.get_or_none("unknown")
            >>> if provider is None:
            ...     print("Provider not found")
        """
        with self._instance_lock:
            return self._providers.get(name)

    def detect_from_url(self, remote_url: str) -> ProviderPlugin | None:
        """Auto-detect provider from a remote URL.

        Iterates through registered providers and checks their URL patterns
        against the given remote URL.

        Args:
            remote_url: Git remote URL (SSH or HTTPS format).

        Returns:
            Matching provider, or None if no provider matches.

        Example:
            >>> provider = registry.detect_from_url("git@github.com:org/repo.git")
            >>> print(provider.name if provider else "Unknown")
            'github'

            >>> provider = registry.detect_from_url("https://gitlab.com/org/repo")
            >>> print(provider.name if provider else "Unknown")
            'gitlab'
        """
        with self._instance_lock:
            for provider in self._providers.values():
                for pattern in provider.url_patterns:
                    try:
                        if re.search(pattern, remote_url, re.IGNORECASE):
                            logger.debug(
                                "Detected provider '%s' from URL '%s' (pattern: %s)",
                                provider.name,
                                remote_url,
                                pattern,
                            )
                            return provider
                    except re.error as e:
                        logger.warning(
                            "Invalid regex pattern '%s' for provider '%s': %s",
                            pattern,
                            provider.name,
                            e,
                        )

        logger.debug("No provider detected for URL: %s", remote_url)
        return None

    def detect_from_repo(
        self,
        workspace_root: Path,
        repo_name: str,
    ) -> ProviderPlugin | None:
        """Auto-detect provider from a repository's remote URL.

        Gets the remote URL from the repository and uses detect_from_url()
        to find the matching provider.

        Args:
            workspace_root: Root directory of the workspace.
            repo_name: Name of the repository to check.

        Returns:
            Matching provider, or None if no provider matches or repo not found.

        Example:
            >>> provider = registry.detect_from_repo(Path("/workspace"), "my-repo")
            >>> if provider:
            ...     print(f"Detected: {provider.display_name}")
        """
        # Import here to avoid circular imports
        from gitweave.git.operations import GitOperations

        try:
            git_ops = GitOperations(workspace_root)
            remote_url = git_ops.get_remote_url(repo_name)

            if remote_url:
                return self.detect_from_url(remote_url)

            logger.debug("No remote URL found for repo: %s", repo_name)
            return None

        except Exception as e:
            logger.debug("Error getting remote URL for '%s': %s", repo_name, e)
            return None

    def set_default(self, name: str) -> None:
        """Set the default provider.

        The default provider is used when no provider can be auto-detected
        or when operations need a fallback.

        Args:
            name: Name of the provider to set as default.

        Raises:
            ProviderNotFoundError: If the provider is not registered.

        Example:
            >>> registry.set_default("github")
            >>> print(registry.default.name)
            'github'
        """
        with self._instance_lock:
            if name not in self._providers:
                raise ProviderNotFoundError(name, list(self._providers.keys()))
            self._default_provider = name
            logger.debug("Set default provider: %s", name)

    def clear_default(self) -> None:
        """Clear the default provider setting.

        Example:
            >>> registry.set_default("github")
            >>> registry.clear_default()
            >>> print(registry.default)
            None
        """
        with self._instance_lock:
            self._default_provider = None

    @property
    def default(self) -> ProviderPlugin | None:
        """Get the default provider.

        Returns:
            The default provider, or None if not set.

        Example:
            >>> if registry.default:
            ...     print(f"Default: {registry.default.display_name}")
        """
        with self._instance_lock:
            if self._default_provider:
                return self._providers.get(self._default_provider)
            return None

    @property
    def names(self) -> list[str]:
        """Get list of all registered provider names.

        Returns:
            Sorted list of provider names.

        Example:
            >>> print(registry.names)
            ['bitbucket', 'github', 'gitlab']
        """
        with self._instance_lock:
            return sorted(self._providers.keys())

    @property
    def providers(self) -> dict[str, ProviderPlugin]:
        """Get all registered providers.

        Returns a copy of the providers dictionary to prevent external
        modification.

        Returns:
            Dictionary mapping names to provider plugins.
        """
        with self._instance_lock:
            return dict(self._providers)

    def __len__(self) -> int:
        """Get the number of registered providers.

        Returns:
            Number of registered providers.
        """
        with self._instance_lock:
            return len(self._providers)

    def __contains__(self, name: str) -> bool:
        """Check if a provider is registered.

        Args:
            name: Provider name to check.

        Returns:
            True if the provider is registered.

        Example:
            >>> "github" in registry
            True
        """
        with self._instance_lock:
            return name in self._providers

    def __iter__(self) -> Iterator[str]:
        """Iterate over provider names.

        Yields:
            Provider names in sorted order.
        """
        # Return copy of sorted names to avoid modification during iteration
        with self._instance_lock:
            names = sorted(self._providers.keys())
        yield from names


# =============================================================================
# Module-Level Convenience Functions
# =============================================================================


def get_provider_registry() -> ProviderRegistry:
    """Get the global provider registry.

    This is the recommended way to access the provider registry throughout
    the application.

    Returns:
        The global ProviderRegistry singleton instance.

    Example:
        >>> registry = get_provider_registry()
        >>> registry.register(MyProvider())
    """
    return ProviderRegistry.get_instance()


def register_provider(provider: ProviderPlugin, force: bool = False) -> None:
    """Register a provider with the global registry.

    Convenience function that registers a provider with the singleton
    registry instance.

    Args:
        provider: The provider plugin to register.
        force: If True, replace existing provider with same name.

    Example:
        >>> register_provider(GitHubProvider())
        >>> register_provider(GitLabProvider())
    """
    get_provider_registry().register(provider, force=force)


def get_provider(name: str) -> ProviderPlugin:
    """Get a provider from the global registry by name.

    Convenience function for retrieving a provider.

    Args:
        name: Provider name to retrieve.

    Returns:
        The provider plugin instance.

    Raises:
        ProviderNotFoundError: If the provider is not registered.

    Example:
        >>> provider = get_provider("github")
    """
    return get_provider_registry().get(name)


def detect_provider_from_url(remote_url: str) -> ProviderPlugin | None:
    """Detect provider from a remote URL using the global registry.

    Convenience function for provider auto-detection.

    Args:
        remote_url: Git remote URL to analyze.

    Returns:
        Matching provider, or None if no match.

    Example:
        >>> provider = detect_provider_from_url("git@github.com:org/repo.git")
        >>> if provider:
        ...     print(provider.display_name)
    """
    return get_provider_registry().detect_from_url(remote_url)


# =============================================================================
# Module Exports
# =============================================================================

__all__ = [
    "ProviderAlreadyRegisteredError",
    "ProviderNotFoundError",
    "ProviderRegistry",
    "detect_provider_from_url",
    "get_provider",
    "get_provider_registry",
    "register_provider",
]
