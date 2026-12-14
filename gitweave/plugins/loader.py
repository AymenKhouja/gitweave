"""Plugin loader for discovering and loading PR command plugins.

This module provides the PluginLoader class that handles automatic
discovery of plugins from multiple plugin directories. It scans for modules
matching the naming convention `pr_*.py` and loads any plugins they export.

Plugin directories are searched in priority order:
1. Built-in plugins (gitweave/plugins/)
2. Provider-specific user plugins (~/.gitweave/plugins/<provider>/)
3. Generic user plugins (~/.gitweave/plugins/)
4. Environment variable paths (GITWEAVE_PLUGIN_PATH)
5. Config file paths (plugin_paths in registry.yaml)

When duplicate plugin names are found, the first-loaded plugin (higher priority)
wins, and a warning is logged for the duplicate.

Provider-Specific Plugin Discovery:
    For providers like GitHub, plugins can be placed in provider-specific
    directories for better organization:

    - ~/.gitweave/plugins/github/pr_*.py  (provider-specific)
    - ~/.gitweave/plugins/pr_*.py         (generic, works with any provider)

    Provider-specific plugins have higher priority than generic plugins.

Example:
    >>> from gitweave.plugins.loader import discover_plugins, load_all_plugins
    >>>
    >>> # Discover and register all plugins
    >>> plugins = discover_plugins()
    >>> for plugin in plugins:
    ...     print(f"Discovered: {plugin.name}")
    >>>
    >>> # Discover provider-specific plugins
    >>> from gitweave.plugins.loader import ProviderPluginLoader
    >>> loader = ProviderPluginLoader(provider_name="github")
    >>> plugins = loader.discover()
    >>>
    >>> # Or use the convenience function
    >>> load_all_plugins()
"""

from __future__ import annotations

import importlib
import importlib.util
import logging
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from gitweave.plugins.base import (
    PluginLoadError,
    PRCommandPlugin,
)
from gitweave.plugins.registry import register_plugin

if TYPE_CHECKING:
    from collections.abc import Sequence

# Module logger
logger = logging.getLogger(__name__)

# Plugin file naming convention
PLUGIN_PREFIX = "pr_"
PLUGIN_SUFFIX = ".py"

# Attribute name for plugin instances in modules
PLUGIN_INSTANCE_ATTR = "plugin"
PLUGIN_FACTORY_ATTR = "create_plugin"


class PluginLoader:
    """Loader for discovering and loading PR command plugins.

    The loader scans plugin directories for modules matching the
    naming convention `pr_*.py` and loads any plugins they export.
    Plugins can be exported in two ways:

    1. Module-level `plugin` attribute: An instance of PRCommandPlugin
    2. Module-level `create_plugin()` function: A factory that returns
       a PRCommandPlugin instance

    Supports loading from multiple directories with priority-based
    duplicate handling. When a plugin name is already loaded, subsequent
    plugins with the same name are skipped with a warning.

    Attributes:
        plugins_dirs: List of paths to plugin directories, in priority order.
        _loaded_modules: Set of module names that have been loaded.
        _loaded_plugin_names: Set of plugin names that have been loaded.

    Example:
        >>> loader = PluginLoader()
        >>> plugins = loader.discover()
        >>> for plugin in plugins:
        ...     print(f"Found: {plugin.name}")
    """

    def __init__(
        self,
        plugins_dir: Path | None = None,
        *,
        plugins_dirs: Sequence[Path] | None = None,
    ) -> None:
        """Initialize the loader.

        Args:
            plugins_dir: Path to a single plugins directory. If None and
                plugins_dirs is also None, uses the default built-in
                plugins directory (same directory as this module).
            plugins_dirs: List of paths to plugin directories, in priority
                order. If provided, takes precedence over plugins_dir.

        Note:
            Either plugins_dir or plugins_dirs can be used, but not both
            simultaneously. If plugins_dirs is provided, plugins_dir is ignored.
        """
        if plugins_dirs is not None:
            self.plugins_dirs = list(plugins_dirs)
        elif plugins_dir is not None:
            self.plugins_dirs = [plugins_dir]
        else:
            # Default to the directory containing this module (built-in)
            self.plugins_dirs = [Path(__file__).parent]

        self._loaded_modules: set[str] = set()
        self._loaded_plugin_names: set[str] = set()

    @property
    def plugins_dir(self) -> Path:
        """Get the primary plugins directory (for backward compatibility).

        Returns:
            The first plugins directory in the list.

        Raises:
            IndexError: If no plugins directories are configured.
        """
        return self.plugins_dirs[0]

    def discover(self) -> list[PRCommandPlugin]:
        """Discover all plugins from all configured directories.

        Scans all configured directories for files matching `pr_*.py`
        and attempts to load a plugin from each one. Returns a list of
        successfully loaded plugins.

        Directories are processed in order, and when duplicate plugin
        names are found, the first-loaded plugin wins (higher priority
        directories have higher priority).

        Returns:
            List of discovered plugin instances.

        Example:
            >>> loader = PluginLoader()
            >>> plugins = loader.discover()
            >>> print(len(plugins))
        """
        plugins: list[PRCommandPlugin] = []

        for directory in self.plugins_dirs:
            dir_plugins = self._discover_from_directory(directory)
            plugins.extend(dir_plugins)

        logger.info(
            "Discovered %d plugins from %d directories",
            len(plugins),
            len(self.plugins_dirs),
        )
        return plugins

    def _discover_from_directory(self, plugins_dir: Path) -> list[PRCommandPlugin]:
        """Discover plugins from a single directory.

        Args:
            plugins_dir: Path to the plugins directory.

        Returns:
            List of discovered plugin instances from this directory.
        """
        plugins: list[PRCommandPlugin] = []

        if not plugins_dir.is_dir():
            logger.debug("Plugins directory does not exist: %s", plugins_dir)
            return plugins

        # Find all plugin files
        plugin_files = sorted(plugins_dir.glob(f"{PLUGIN_PREFIX}*{PLUGIN_SUFFIX}"))

        for plugin_file in plugin_files:
            # Skip __init__.py and similar
            if plugin_file.name.startswith("__"):
                continue

            try:
                plugin = self._load_plugin_from_file(plugin_file, plugins_dir)
                if plugin:
                    plugins.append(plugin)
            except PluginLoadError as e:
                logger.error("Failed to load plugin from %s: %s", plugin_file, e)
            except Exception as e:
                logger.error(
                    "Unexpected error loading plugin from %s: %s",
                    plugin_file,
                    e,
                    exc_info=True,
                )

        logger.debug("Discovered %d plugins from %s", len(plugins), plugins_dir)
        return plugins

    def _load_plugin_from_file(
        self,
        plugin_file: Path,
        plugins_dir: Path,
    ) -> PRCommandPlugin | None:
        """Load a plugin from a file.

        Imports the module and looks for either a `plugin` attribute
        or a `create_plugin()` factory function.

        Args:
            plugin_file: Path to the plugin file.
            plugins_dir: Path to the parent plugins directory.

        Returns:
            The loaded plugin instance, or None if no plugin was found
            or the plugin name was already loaded.

        Raises:
            PluginLoadError: If the module fails to import or the plugin
                fails to instantiate.
        """
        # Generate a unique module name based on directory
        # For built-in: gitweave.plugins.pr_create
        # For user: gitweave_user_plugins.pr_hello
        # For other: gitweave_plugins_<hash>.pr_foo
        module_name = self._generate_module_name(plugin_file, plugins_dir)

        # Check if already loaded
        if module_name in self._loaded_modules:
            logger.debug("Module %s already loaded, skipping", module_name)
            return None

        try:
            # Import the module
            if module_name in sys.modules:
                module = sys.modules[module_name]
            else:
                spec = importlib.util.spec_from_file_location(module_name, plugin_file)
                if spec is None or spec.loader is None:
                    raise PluginLoadError(
                        f"Cannot create module spec for {plugin_file}",
                        plugin_name=plugin_file.stem,
                    )

                module = importlib.util.module_from_spec(spec)
                sys.modules[module_name] = module
                spec.loader.exec_module(module)

            self._loaded_modules.add(module_name)

        except PluginLoadError:
            raise
        except Exception as e:
            raise PluginLoadError(
                f"Failed to import module: {e}",
                plugin_name=plugin_file.stem,
                cause=e,
            ) from e

        # Try to get plugin instance
        plugin = self._get_plugin_from_module(module, plugin_file.stem, plugins_dir)

        # Check for duplicate plugin names
        if plugin is not None:
            if plugin.name in self._loaded_plugin_names:
                logger.warning(
                    "Duplicate plugin name '%s' found in %s. "
                    "Skipping (a plugin with this name was already loaded).",
                    plugin.name,
                    plugin_file,
                )
                return None
            self._loaded_plugin_names.add(plugin.name)

        return plugin

    def _generate_module_name(self, plugin_file: Path, plugins_dir: Path) -> str:
        """Generate a unique module name for a plugin file.

        Args:
            plugin_file: Path to the plugin file.
            plugins_dir: Path to the parent plugins directory.

        Returns:
            A unique module name for the plugin.
        """
        # Plugins shipped inside the gitweave package keep their real dotted
        # module path, so importing them normally reuses the same module.
        package_root = Path(__file__).resolve().parent.parent
        try:
            rel = plugins_dir.resolve().relative_to(package_root)
        except ValueError:
            rel = None
        if rel is not None:
            return ".".join(("gitweave", *rel.parts, plugin_file.stem))

        # External plugins use a separate namespace based on directory hash
        # This prevents naming conflicts
        dir_hash = abs(hash(str(plugins_dir.resolve()))) % (10**8)
        return f"gitweave_plugins_{dir_hash}.{plugin_file.stem}"

    def _get_plugin_from_module(
        self,
        module: object,
        file_stem: str,
        plugins_dir: Path,
    ) -> PRCommandPlugin | None:
        """Extract a plugin from a loaded module.

        Looks for:
        1. A `plugin` attribute that is a PRCommandPlugin instance
        2. A `create_plugin()` factory function that returns a plugin

        Args:
            module: The loaded Python module.
            file_stem: The file stem for error messages.
            plugins_dir: Path to the plugins directory (for logging).

        Returns:
            The plugin instance, or None if no plugin was found.

        Raises:
            PluginLoadError: If the plugin factory fails.
        """
        # Try module-level plugin instance
        plugin_instance = getattr(module, PLUGIN_INSTANCE_ATTR, None)
        if plugin_instance is not None:
            if isinstance(plugin_instance, PRCommandPlugin):
                logger.debug(
                    "Found plugin instance '%s' in %s (from %s)",
                    plugin_instance.name,
                    file_stem,
                    plugins_dir,
                )
                return plugin_instance
            else:
                logger.warning(
                    "Module %s has 'plugin' attribute but it's not a PRCommandPlugin",
                    file_stem,
                )

        # Try factory function
        factory = getattr(module, PLUGIN_FACTORY_ATTR, None)
        if factory is not None and callable(factory):
            try:
                plugin = factory()
                if isinstance(plugin, PRCommandPlugin):
                    logger.debug(
                        "Created plugin '%s' from factory in %s (from %s)",
                        plugin.name,
                        file_stem,
                        plugins_dir,
                    )
                    return plugin
                else:
                    logger.warning(
                        "Factory in %s returned non-PRCommandPlugin: %s",
                        file_stem,
                        type(plugin).__name__,
                    )
            except Exception as e:
                raise PluginLoadError(
                    f"Plugin factory failed: {e}",
                    plugin_name=file_stem,
                    cause=e,
                ) from e

        logger.debug("No plugin found in module %s", file_stem)
        return None

    def load_and_register(self) -> list[str]:
        """Discover plugins and register them with the global registry.

        Returns:
            List of registered plugin names.

        Example:
            >>> loader = PluginLoader()
            >>> names = loader.load_and_register()
            >>> print(names)
            ['create', 'list', 'merge', ...]
        """
        plugins = self.discover()
        names: list[str] = []

        for plugin in plugins:
            try:
                register_plugin(plugin)
                names.append(plugin.name)
            except Exception as e:
                logger.error("Failed to register plugin '%s': %s", plugin.name, e)

        return names


class MultiDirectoryPluginLoader(PluginLoader):
    """Convenience class for loading plugins from multiple directories.

    This class is a specialized PluginLoader that uses the plugin directory
    discovery function to automatically find all plugin directories.

    Example:
        >>> from gitweave.plugins.loader import MultiDirectoryPluginLoader
        >>> loader = MultiDirectoryPluginLoader()
        >>> plugins = loader.discover()
    """

    def __init__(
        self,
        config: WorkspaceConfig | None = None,
        *,
        include_builtin: bool = True,
    ) -> None:
        """Initialize the multi-directory loader.

        Args:
            config: Optional WorkspaceConfig with plugin_paths. If None,
                only built-in, user, and environment paths are used.
            include_builtin: If True (default), include built-in plugins.
                Set to False to load only user/external plugins.
        """
        # Import here to avoid circular imports
        from gitweave.core.config import discover_plugin_directories

        directories = discover_plugin_directories(config)

        if not include_builtin:
            builtin_dir = get_builtin_plugins_dir().resolve()
            directories = [d for d in directories if d.resolve() != builtin_dir]

        super().__init__(plugins_dirs=directories)


class ProviderPluginLoader(PluginLoader):
    """Plugin loader with provider-specific directory support.

    This loader discovers plugins from both provider-specific directories
    and generic plugin directories. Provider-specific plugins have higher
    priority than generic plugins.

    Plugin directories are searched in priority order:
    1. Provider-specific built-in: gitweave/providers/<provider>/plugins/ (HIGHEST)
    2. Provider-specific user: ~/.gitweave/plugins/<provider>/
    3. Generic user: ~/.gitweave/plugins/
    4. Environment variable paths
    5. Config file paths
    6. Generic built-in: gitweave/plugins/ (LOWEST)

    Example:
        >>> from gitweave.plugins.loader import ProviderPluginLoader
        >>>
        >>> # Load GitHub-specific plugins
        >>> loader = ProviderPluginLoader(provider_name="github")
        >>> plugins = loader.discover()
        >>> for plugin in plugins:
        ...     print(f"Found: {plugin.name}")
        >>>
        >>> # Exclude built-in provider plugins
        >>> loader = ProviderPluginLoader(
        ...     provider_name="github",
        ...     include_builtin_provider=False,
        ... )
    """

    def __init__(
        self,
        provider_name: str,
        config: WorkspaceConfig | None = None,
        *,
        include_builtin: bool = True,
        include_builtin_provider: bool = True,
        builtin_commands_dir: Path | None = None,
    ) -> None:
        """Initialize the provider plugin loader.

        Args:
            provider_name: Name of the provider (e.g., "github", "gitlab").
            config: Optional WorkspaceConfig with plugin_paths.
            include_builtin: If True (default), include generic built-in plugins
                from gitweave/plugins/.
            include_builtin_provider: If True (default), include provider-specific
                built-in plugins from gitweave/providers/<provider>/plugins/.
                These have HIGHEST priority in the plugin discovery order.
            builtin_commands_dir: Optional path to the provider's built-in
                commands directory (e.g., providers/github/commands/).
                These are NOT loaded as plugins but are used for logging.
        """
        self.provider_name = provider_name
        self.builtin_commands_dir = builtin_commands_dir
        self._include_builtin_provider = include_builtin_provider

        directories = self._discover_provider_plugin_directories(
            config,
            include_builtin=include_builtin,
            include_builtin_provider=include_builtin_provider,
        )

        super().__init__(plugins_dirs=directories)

    def _discover_provider_plugin_directories(
        self,
        config: WorkspaceConfig | None,
        *,
        include_builtin: bool,
        include_builtin_provider: bool,
    ) -> list[Path]:
        """Discover plugin directories with provider-specific support.

        Returns directories in priority order:
        1. Provider-specific built-in plugins (gitweave/providers/<provider>/plugins/)
        2. Provider-specific user plugins (~/.gitweave/plugins/<provider>/)
        3. Generic user plugins (~/.gitweave/plugins/)
        4. Environment variable paths
        5. Config file paths
        6. Generic built-in plugins (gitweave/plugins/)

        Args:
            config: Optional WorkspaceConfig.
            include_builtin: Whether to include generic built-in plugins directory.
            include_builtin_provider: Whether to include provider-specific
                built-in plugins directory (HIGHEST priority).

        Returns:
            List of plugin directories in priority order.
        """
        # Import here to avoid circular imports
        import os

        from gitweave.core.config import (
            GITWEAVE_PLUGIN_PATH_ENV,
            get_builtin_plugins_dir,
            get_user_plugins_dir,
        )

        directories: list[Path] = []
        seen_paths: set[Path] = set()

        def add_directory(path: Path) -> None:
            """Add a directory if it exists and is unique."""
            try:
                resolved = path.resolve()
                if resolved in seen_paths:
                    return
                if resolved.is_dir():
                    directories.append(resolved)
                    seen_paths.add(resolved)
                    logger.debug(
                        "Provider '%s' plugin directory: %s",
                        self.provider_name,
                        resolved,
                    )
            except OSError:
                pass

        # 1. Provider-specific built-in plugins have HIGHEST priority
        #    gitweave/providers/<provider>/plugins/
        if include_builtin_provider:
            provider_builtin_dir = get_provider_builtin_plugins_dir(self.provider_name)
            add_directory(provider_builtin_dir)

        # 2. Provider-specific user plugins
        #    ~/.gitweave/plugins/<provider>/
        user_dir = get_user_plugins_dir()
        provider_user_dir = user_dir / self.provider_name
        add_directory(provider_user_dir)

        # 3. Generic user plugins
        add_directory(user_dir)

        # 4. Environment variable paths
        env_paths = os.environ.get(GITWEAVE_PLUGIN_PATH_ENV, "")
        if env_paths:
            for raw_path in env_paths.split(os.pathsep):
                stripped_path = raw_path.strip()
                if stripped_path:
                    # Also check for provider-specific subdirectory in env paths
                    env_path = Path(stripped_path)
                    provider_env_path = env_path / self.provider_name
                    add_directory(provider_env_path)
                    add_directory(env_path)

        # 5. Config file paths
        if config is not None and config.plugin_paths:
            for path_str in config.plugin_paths:
                config_path = Path(path_str)
                provider_config_path = config_path / self.provider_name
                add_directory(provider_config_path)
                add_directory(config_path)

        # 6. Generic built-in plugins (lowest priority)
        if include_builtin:
            builtin_dir = get_builtin_plugins_dir()
            add_directory(builtin_dir)

        return directories


def discover_provider_plugins(
    provider_name: str,
    config: WorkspaceConfig | None = None,
    *,
    include_builtin: bool = True,
    include_builtin_provider: bool = True,
) -> list[PRCommandPlugin]:
    """Discover plugins for a specific provider.

    This function discovers plugins from both provider-specific directories
    and generic plugin directories, with provider-specific built-in plugins
    having the highest priority.

    Plugin directories are searched in priority order:
    1. Provider-specific built-in: gitweave/providers/<provider>/plugins/ (HIGHEST)
    2. Provider-specific user: ~/.gitweave/plugins/<provider>/
    3. Generic user: ~/.gitweave/plugins/
    4. Environment variable paths
    5. Config file paths
    6. Generic built-in: gitweave/plugins/ (LOWEST)

    Args:
        provider_name: Name of the provider (e.g., "github", "gitlab").
        config: Optional WorkspaceConfig with plugin_paths.
        include_builtin: If True (default), include generic built-in plugins.
        include_builtin_provider: If True (default), include provider-specific
            built-in plugins from gitweave/providers/<provider>/plugins/.

    Returns:
        List of discovered plugin instances.

    Example:
        >>> plugins = discover_provider_plugins("github")
        >>> for plugin in plugins:
        ...     print(f"Found: {plugin.name}")
        >>>
        >>> # Exclude provider built-in plugins
        >>> plugins = discover_provider_plugins("github", include_builtin_provider=False)
    """
    loader = ProviderPluginLoader(
        provider_name=provider_name,
        config=config,
        include_builtin=include_builtin,
        include_builtin_provider=include_builtin_provider,
    )
    return loader.discover()


# For TYPE_CHECKING only - avoid circular import at runtime
if TYPE_CHECKING:
    from gitweave.core.config import WorkspaceConfig


def discover_plugins(plugins_dir: Path | None = None) -> list[PRCommandPlugin]:
    """Discover all plugins in the plugins directory.

    Convenience function that creates a PluginLoader and discovers
    all plugins.

    Args:
        plugins_dir: Optional path to the plugins directory.

    Returns:
        List of discovered plugin instances.

    Example:
        >>> plugins = discover_plugins()
        >>> for p in plugins:
        ...     print(p.name)
    """
    loader = PluginLoader(plugins_dir)
    return loader.discover()


def discover_plugins_from_directories(
    directories: Sequence[Path],
) -> list[PRCommandPlugin]:
    """Discover plugins from multiple directories.

    Convenience function that creates a PluginLoader with multiple
    directories and discovers all plugins.

    Args:
        directories: List of plugin directories, in priority order.

    Returns:
        List of discovered plugin instances.

    Example:
        >>> from pathlib import Path
        >>> dirs = [Path("~/.gitweave/plugins").expanduser(), Path("/opt/plugins")]
        >>> plugins = discover_plugins_from_directories(dirs)
    """
    loader = PluginLoader(plugins_dirs=directories)
    return loader.discover()


def discover_all_plugins(
    config: WorkspaceConfig | None = None,
) -> list[PRCommandPlugin]:
    """Discover plugins from all configured directories.

    Convenience function that discovers plugins from all directories:
    built-in, user, environment, and config-specified paths.

    Args:
        config: Optional WorkspaceConfig with plugin_paths.

    Returns:
        List of discovered plugin instances.

    Example:
        >>> plugins = discover_all_plugins()
        >>> print(f"Found {len(plugins)} plugins")
    """
    loader = MultiDirectoryPluginLoader(config)
    return loader.discover()


def load_all_plugins(plugins_dir: Path | None = None) -> list[str]:
    """Discover and register all plugins with the global registry.

    Convenience function that creates a PluginLoader, discovers all
    plugins, and registers them with the global registry.

    Args:
        plugins_dir: Optional path to the plugins directory.

    Returns:
        List of registered plugin names.

    Example:
        >>> names = load_all_plugins()
        >>> print(names)
        ['create', 'list', 'merge', ...]
    """
    loader = PluginLoader(plugins_dir)
    return loader.load_and_register()


def load_plugins_from_directories(
    directories: Sequence[Path],
) -> list[str]:
    """Load and register plugins from multiple directories.

    Args:
        directories: List of plugin directories, in priority order.

    Returns:
        List of registered plugin names.

    Example:
        >>> from pathlib import Path
        >>> dirs = [Path("~/.gitweave/plugins").expanduser()]
        >>> names = load_plugins_from_directories(dirs)
    """
    loader = PluginLoader(plugins_dirs=directories)
    return loader.load_and_register()


def load_all_configured_plugins(
    config: WorkspaceConfig | None = None,
) -> list[str]:
    """Load and register plugins from all configured directories.

    This is the main entry point for loading plugins from all sources:
    built-in, user, environment, and config-specified paths.

    Args:
        config: Optional WorkspaceConfig with plugin_paths.

    Returns:
        List of registered plugin names.

    Example:
        >>> names = load_all_configured_plugins()
        >>> print(f"Loaded {len(names)} plugins")
    """
    loader = MultiDirectoryPluginLoader(config)
    return loader.load_and_register()


def get_builtin_plugins_dir() -> Path:
    """Get the path to the built-in plugins directory.

    Returns:
        Path to the plugins directory bundled with gitweave.
    """
    return Path(__file__).parent


def get_provider_builtin_plugins_dir(provider_name: str) -> Path:
    """Get the path to built-in plugins for a specific provider.

    This returns the path to the provider's built-in plugins directory
    located at gitweave/providers/<provider>/plugins/.

    Args:
        provider_name: Name of the provider (e.g., "github", "gitlab").

    Returns:
        Path to the provider's built-in plugins directory.

    Example:
        >>> path = get_provider_builtin_plugins_dir("github")
        >>> print(path)
        .../gitweave/providers/github/plugins
    """
    providers_dir = Path(__file__).parent.parent / "providers"
    return providers_dir / provider_name / "plugins"


__all__ = [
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
]
