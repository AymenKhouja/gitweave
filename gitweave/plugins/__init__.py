"""Generic plugin infrastructure for GitWeave.

This module provides the base plugin infrastructure that can be reused by
different providers. The actual PR command plugins are now provider-scoped
and live in gitweave.providers.<provider>.plugins/.

For GitHub-specific plugins, see:
- gitweave.providers.github.plugins (GitHub plugin system)
- gitweave.providers.github.plugins.commands (built-in GitHub commands)

This module provides:
- PRCommandPlugin protocol for generic plugin interface
- BasePRCommandPlugin base class for convenience
- PluginContext for passing context to plugins
- PluginRegistry for managing plugin collections
- PluginLoader for discovering plugins from directories

Example:
    To create a custom plugin:

    >>> from gitweave.plugins import BasePRCommandPlugin
    >>> import click
    >>>
    >>> class MyPlugin(BasePRCommandPlugin):
    ...     @property
    ...     def name(self) -> str:
    ...         return "my-command"
    ...
    ...     @property
    ...     def description(self) -> str:
    ...         return "My custom command"
    ...
    ...     def create_command(self) -> click.Command:
    ...         @click.command()
    ...         def my_cmd():
    ...             print("Hello from my plugin!")
    ...         return my_cmd
    >>>
    >>> plugin = MyPlugin()

For provider-specific plugins, place them in:
- GitHub: ~/.gitweave/providers/github/plugins/pr_<name>.py
- GitLab: ~/.gitweave/providers/gitlab/plugins/pr_<name>.py
"""

from __future__ import annotations

from gitweave.plugins.base import (
    BasePRCommandPlugin,
    PluginContext,
    PluginError,
    PluginInitializationError,
    PluginLoadError,
    PluginNotFoundError,
    PRCommandPlugin,
)
from gitweave.plugins.helpers import (
    command_to_plugin,
    create_plugin_class,
)
from gitweave.plugins.loader import (
    MultiDirectoryPluginLoader,
    PluginLoader,
    ProviderPluginLoader,
    discover_all_plugins,
    discover_plugins,
    discover_plugins_from_directories,
    discover_provider_plugins,
    get_builtin_plugins_dir,
    get_provider_builtin_plugins_dir,
    load_all_configured_plugins,
    load_all_plugins,
    load_plugins_from_directories,
)
from gitweave.plugins.registry import (
    PluginRegistry,
    get_registry,
    register_plugin,
    reset_registry,
)

__all__ = [
    # Protocol and base classes
    "BasePRCommandPlugin",
    "PRCommandPlugin",
    "PluginContext",
    # Exceptions
    "PluginError",
    "PluginInitializationError",
    "PluginLoadError",
    "PluginNotFoundError",
    # Registry
    "PluginRegistry",
    "get_registry",
    "register_plugin",
    "reset_registry",
    # Loader
    "MultiDirectoryPluginLoader",
    "PluginLoader",
    "ProviderPluginLoader",
    "discover_all_plugins",
    "discover_plugins",
    "discover_plugins_from_directories",
    "discover_provider_plugins",
    "get_builtin_plugins_dir",
    "get_provider_builtin_plugins_dir",
    "load_all_configured_plugins",
    "load_all_plugins",
    "load_plugins_from_directories",
    # Helpers
    "command_to_plugin",
    "create_plugin_class",
]
