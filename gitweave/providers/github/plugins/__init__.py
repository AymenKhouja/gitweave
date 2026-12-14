"""GitHub provider plugins.

Plugins are discovered automatically by ProviderPluginLoader.
"""

from pathlib import Path

from gitweave.plugins import (
    BasePRCommandPlugin,
    PluginContext,
    PluginError,
    PRCommandPlugin,
    discover_provider_plugins,
)

PROVIDER_NAME = "github"


def get_plugins_dir() -> Path:
    """Get the path to the built-in GitHub plugins directory.

    Returns:
        Path to this plugins directory.
    """
    return Path(__file__).parent


def discover_github_plugins(config=None, *, include_builtin: bool = True):
    """Discover plugins for the GitHub provider.

    Args:
        config: Optional WorkspaceConfig with plugin_paths.
        include_builtin: If True (default), include built-in plugins.

    Returns:
        List of discovered plugin instances.
    """
    return discover_provider_plugins(PROVIDER_NAME, config, include_builtin=include_builtin)


__all__ = [
    "PROVIDER_NAME",
    "BasePRCommandPlugin",
    "PRCommandPlugin",
    "PluginContext",
    "PluginError",
    "discover_github_plugins",
    "get_plugins_dir",
]
