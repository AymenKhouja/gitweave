"""Plugin registry for managing PR command plugins.

This module provides the PluginRegistry class that manages the collection
of loaded plugins. It handles plugin registration, lookup, and iteration.

Example:
    >>> from gitweave.plugins.registry import PluginRegistry, get_registry
    >>>
    >>> registry = get_registry()
    >>> registry.register(my_plugin)
    >>> plugin = registry.get("my-command")
    >>> for plugin in registry:
    ...     print(plugin.name)
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import TYPE_CHECKING

from gitweave.plugins.base import (
    PluginContext,
    PluginError,
    PluginInitializationError,
    PluginNotFoundError,
)

if TYPE_CHECKING:
    from gitweave.plugins.base import PRCommandPlugin

# Module logger
logger = logging.getLogger(__name__)

# Global registry singleton
_registry: PluginRegistry | None = None


class PluginRegistry:
    """Registry for managing PR command plugins.

    The registry maintains a collection of loaded plugins and provides
    methods for registration, lookup, and iteration. It also manages
    plugin lifecycle (initialization and cleanup).

    Attributes:
        _plugins: Dictionary mapping plugin names to plugin instances.
        _initialized: Set of plugin names that have been initialized.

    Example:
        >>> registry = PluginRegistry()
        >>> registry.register(create_plugin)
        >>> registry.register(list_plugin)
        >>> print(len(registry))  # 2
        >>> registry.initialize_all(context)
        >>> for plugin in registry:
        ...     print(plugin.name)
    """

    def __init__(self) -> None:
        """Initialize an empty registry."""
        self._plugins: dict[str, PRCommandPlugin] = {}
        self._initialized: set[str] = set()

    def register(self, plugin: PRCommandPlugin) -> None:
        """Register a plugin with the registry.

        Adds the plugin to the registry using its name as the key.
        If a plugin with the same name is already registered, it will
        be replaced with a warning.

        Args:
            plugin: The plugin instance to register.

        Raises:
            PluginError: If the plugin name is invalid or empty.

        Example:
            >>> registry.register(MyPlugin())
        """
        name = plugin.name
        if not name:
            raise PluginError("Plugin name cannot be empty")

        if name in self._plugins:
            logger.warning(
                "Plugin '%s' is already registered and will be replaced",
                name,
            )
            # Clean up the old plugin if it was initialized
            if name in self._initialized:
                try:
                    self._plugins[name].cleanup()
                except Exception as e:
                    logger.warning(
                        "Error cleaning up old plugin '%s': %s",
                        name,
                        e,
                    )
                self._initialized.discard(name)

        self._plugins[name] = plugin
        logger.debug("Registered plugin: %s", name)

    def unregister(self, name: str) -> None:
        """Unregister a plugin from the registry.

        Removes the plugin and calls its cleanup method if it was
        initialized.

        Args:
            name: The name of the plugin to unregister.

        Raises:
            PluginNotFoundError: If no plugin with the given name exists.
        """
        if name not in self._plugins:
            raise PluginNotFoundError(name)

        # Clean up if initialized
        if name in self._initialized:
            try:
                self._plugins[name].cleanup()
            except Exception as e:
                logger.warning("Error cleaning up plugin '%s': %s", name, e)
            self._initialized.discard(name)

        del self._plugins[name]
        logger.debug("Unregistered plugin: %s", name)

    def get(self, name: str) -> PRCommandPlugin:
        """Get a plugin by name.

        Args:
            name: The name of the plugin to retrieve.

        Returns:
            The plugin instance.

        Raises:
            PluginNotFoundError: If no plugin with the given name exists.

        Example:
            >>> plugin = registry.get("create")
            >>> command = plugin.create_command()
        """
        if name not in self._plugins:
            raise PluginNotFoundError(name)
        return self._plugins[name]

    def get_optional(self, name: str) -> PRCommandPlugin | None:
        """Get a plugin by name, returning None if not found.

        Args:
            name: The name of the plugin to retrieve.

        Returns:
            The plugin instance, or None if not found.
        """
        return self._plugins.get(name)

    def has(self, name: str) -> bool:
        """Check if a plugin is registered.

        Args:
            name: The name of the plugin to check.

        Returns:
            True if the plugin is registered, False otherwise.
        """
        return name in self._plugins

    def initialize(self, name: str, ctx: PluginContext) -> None:
        """Initialize a specific plugin.

        Calls the plugin's initialize method with the provided context.
        If the plugin is already initialized, this is a no-op.

        Args:
            name: The name of the plugin to initialize.
            ctx: The plugin context to pass to initialize.

        Raises:
            PluginNotFoundError: If no plugin with the given name exists.
            PluginInitializationError: If initialization fails.
        """
        if name not in self._plugins:
            raise PluginNotFoundError(name)

        if name in self._initialized:
            logger.debug("Plugin '%s' is already initialized", name)
            return

        plugin = self._plugins[name]
        try:
            plugin.initialize(ctx)
            self._initialized.add(name)
            logger.debug("Initialized plugin: %s", name)
        except Exception as e:
            raise PluginInitializationError(
                f"Failed to initialize: {e}",
                plugin_name=name,
            ) from e

    def initialize_all(self, ctx: PluginContext) -> list[str]:
        """Initialize all registered plugins.

        Calls initialize on each plugin that hasn't been initialized yet.
        Continues on failure and returns list of failed plugins.

        Args:
            ctx: The plugin context to pass to initialize.

        Returns:
            List of plugin names that failed to initialize.
        """
        failed: list[str] = []
        for name in self._plugins:
            try:
                self.initialize(name, ctx)
            except PluginInitializationError as e:
                logger.error("Failed to initialize plugin '%s': %s", name, e)
                failed.append(name)
        return failed

    def cleanup(self, name: str) -> None:
        """Clean up a specific plugin.

        Calls the plugin's cleanup method. If the plugin is not
        initialized, this is a no-op.

        Args:
            name: The name of the plugin to clean up.

        Raises:
            PluginNotFoundError: If no plugin with the given name exists.
        """
        if name not in self._plugins:
            raise PluginNotFoundError(name)

        if name not in self._initialized:
            logger.debug("Plugin '%s' is not initialized, skipping cleanup", name)
            return

        plugin = self._plugins[name]
        try:
            plugin.cleanup()
            self._initialized.discard(name)
            logger.debug("Cleaned up plugin: %s", name)
        except Exception as e:
            logger.warning("Error cleaning up plugin '%s': %s", name, e)
            # Still mark as not initialized
            self._initialized.discard(name)

    def cleanup_all(self) -> list[str]:
        """Clean up all initialized plugins.

        Calls cleanup on each initialized plugin. Continues on failure
        and returns list of failed plugins.

        Returns:
            List of plugin names that failed to clean up.
        """
        failed: list[str] = []
        # Create copy since we're modifying the set
        for name in list(self._initialized):
            try:
                self.cleanup(name)
            except Exception as e:
                logger.warning("Error cleaning up plugin '%s': %s", name, e)
                failed.append(name)
        return failed

    @property
    def names(self) -> list[str]:
        """Get list of all registered plugin names.

        Returns:
            Sorted list of plugin names.
        """
        return sorted(self._plugins.keys())

    @property
    def plugins(self) -> list[PRCommandPlugin]:
        """Get list of all registered plugins.

        Returns:
            List of plugin instances, sorted by name.
        """
        return [self._plugins[name] for name in self.names]

    def __len__(self) -> int:
        """Get the number of registered plugins."""
        return len(self._plugins)

    def __iter__(self) -> Iterator[PRCommandPlugin]:
        """Iterate over registered plugins in name order."""
        for name in self.names:
            yield self._plugins[name]

    def __contains__(self, name: str) -> bool:
        """Check if a plugin is registered."""
        return name in self._plugins

    def clear(self) -> None:
        """Remove all plugins from the registry.

        Calls cleanup on all initialized plugins before removing them.
        """
        self.cleanup_all()
        self._plugins.clear()
        self._initialized.clear()


def get_registry() -> PluginRegistry:
    """Get the global plugin registry singleton.

    Creates the registry on first call and returns the same instance
    on subsequent calls.

    Returns:
        The global PluginRegistry instance.

    Example:
        >>> registry = get_registry()
        >>> registry.register(my_plugin)
    """
    global _registry
    if _registry is None:
        _registry = PluginRegistry()
    return _registry


def register_plugin(plugin: PRCommandPlugin) -> None:
    """Register a plugin with the global registry.

    Convenience function that registers a plugin with the global
    registry singleton.

    Args:
        plugin: The plugin instance to register.

    Example:
        >>> from gitweave.plugins import register_plugin
        >>> register_plugin(MyPlugin())
    """
    get_registry().register(plugin)


def reset_registry() -> None:
    """Reset the global registry to a new empty instance.

    This is primarily useful for testing to ensure a clean state.
    """
    global _registry
    if _registry is not None:
        _registry.clear()
    _registry = None


__all__ = [
    "PluginRegistry",
    "get_registry",
    "register_plugin",
    "reset_registry",
]
