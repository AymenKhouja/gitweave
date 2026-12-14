"""Unit tests for the plugin architecture.

This module provides tests for:
- Plugin protocol compliance
- Plugin discovery and loading
- Plugin registry operations
- Plugin lifecycle management
- Individual plugin functionality
- Multi-directory plugin loading
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock
from click.testing import CliRunner

import click
import pytest
from gitweave.plugins.base import (
    BasePRCommandPlugin,
    PluginContext,
    PluginError,
    PluginInitializationError,
    PluginLoadError,
    PluginNotFoundError,
    PRCommandPlugin,
)
from gitweave.plugins.loader import (
    MultiDirectoryPluginLoader,
    PluginLoader,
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

# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def mock_workspace_context() -> MagicMock:
    """Create a mock WorkspaceContext for testing."""
    ctx = MagicMock()
    ctx.verbose = False
    ctx.debug = False
    ctx.git_ops = MagicMock()
    ctx.github_ops = MagicMock()
    ctx.config = MagicMock()
    return ctx


@pytest.fixture
def plugin_context(mock_workspace_context: MagicMock) -> PluginContext:
    """Create a PluginContext for testing."""
    return PluginContext(workspace_context=mock_workspace_context)


@pytest.fixture
def registry() -> PluginRegistry:
    """Create a fresh registry for each test."""
    return PluginRegistry()




class SimpleTestPlugin(BasePRCommandPlugin):
    """A simple test plugin for testing purposes."""

    @property
    def name(self) -> str:
        """Return the command name."""
        return "test-command"

    @property
    def description(self) -> str:
        """Return the command description."""
        return "A test command for unit testing"

    def create_command(self) -> click.Command:
        """Create a test command."""

        @click.command()
        def test_cmd() -> None:
            """Test command."""
            pass

        return test_cmd


class FailingInitPlugin(BasePRCommandPlugin):
    """A plugin that fails during initialization."""

    @property
    def name(self) -> str:
        """Return the command name."""
        return "failing-init"

    @property
    def description(self) -> str:
        """Return the command description."""
        return "A plugin that fails to initialize"

    def create_command(self) -> click.Command:
        """Create a command."""

        @click.command()
        def cmd() -> None:
            pass

        return cmd

    def initialize(self, ctx: PluginContext) -> None:
        """Fail during initialization."""
        raise RuntimeError("Initialization failed!")


# =============================================================================
# Plugin Protocol Tests
# =============================================================================


class TestPRCommandPlugin:
    """Tests for PRCommandPlugin protocol."""

    def test_simple_plugin_implements_protocol(self) -> None:
        """Test that SimpleTestPlugin implements PRCommandPlugin protocol."""
        plugin = SimpleTestPlugin()
        assert isinstance(plugin, PRCommandPlugin)

    def test_plugin_has_required_properties(self) -> None:
        """Test that plugin has all required properties."""
        plugin = SimpleTestPlugin()
        assert plugin.name == "test-command"
        assert plugin.description == "A test command for unit testing"

    def test_plugin_creates_command(self) -> None:
        """Test that plugin creates a Click command."""
        plugin = SimpleTestPlugin()
        command = plugin.create_command()
        assert isinstance(command, click.Command)


# =============================================================================
# Base Plugin Tests
# =============================================================================


class TestBasePRCommandPlugin:
    """Tests for BasePRCommandPlugin class."""

    def test_initialize_stores_context(
        self, plugin_context: PluginContext
    ) -> None:
        """Test that initialize stores the context."""
        plugin = SimpleTestPlugin()
        plugin.initialize(plugin_context)
        assert plugin._context is plugin_context

    def test_context_property_returns_stored_context(
        self, plugin_context: PluginContext
    ) -> None:
        """Test that context property returns stored context."""
        plugin = SimpleTestPlugin()
        plugin.initialize(plugin_context)
        assert plugin.context is plugin_context

    def test_context_property_raises_without_initialization(self) -> None:
        """Test that context property raises if not initialized."""
        plugin = SimpleTestPlugin()
        with pytest.raises(RuntimeError, match="has not been initialized"):
            _ = plugin.context

    def test_cleanup_clears_context(
        self, plugin_context: PluginContext
    ) -> None:
        """Test that cleanup clears the context."""
        plugin = SimpleTestPlugin()
        plugin.initialize(plugin_context)
        plugin.cleanup()
        assert plugin._context is None


# =============================================================================
# Plugin Context Tests
# =============================================================================


class TestPluginContext:
    """Tests for PluginContext class."""

    def test_context_stores_workspace_context(
        self, mock_workspace_context: MagicMock
    ) -> None:
        """Test that context stores workspace context."""
        ctx = PluginContext(workspace_context=mock_workspace_context)
        assert ctx.workspace_context is mock_workspace_context

    def test_context_default_values(
        self, mock_workspace_context: MagicMock
    ) -> None:
        """Test context default values."""
        ctx = PluginContext(workspace_context=mock_workspace_context)
        assert ctx.verbose is False
        assert ctx.debug is False
        assert ctx.extra == {}

    def test_context_custom_values(
        self, mock_workspace_context: MagicMock
    ) -> None:
        """Test context with custom values."""
        ctx = PluginContext(
            workspace_context=mock_workspace_context,
            verbose=True,
            debug=True,
            extra={"key": "value"},
        )
        assert ctx.verbose is True
        assert ctx.debug is True
        assert ctx.extra == {"key": "value"}

    def test_git_ops_property(
        self, mock_workspace_context: MagicMock
    ) -> None:
        """Test git_ops property delegates to workspace context."""
        ctx = PluginContext(workspace_context=mock_workspace_context)
        assert ctx.git_ops is mock_workspace_context.git_ops

    def test_github_ops_property(
        self, mock_workspace_context: MagicMock
    ) -> None:
        """Test github_ops property delegates to workspace context."""
        ctx = PluginContext(workspace_context=mock_workspace_context)
        assert ctx.github_ops is mock_workspace_context.github_ops


# =============================================================================
# Plugin Exception Tests
# =============================================================================


class TestPluginExceptions:
    """Tests for plugin exceptions."""

    def test_plugin_error_message(self) -> None:
        """Test PluginError message formatting."""
        error = PluginError("Test error")
        assert str(error) == "Test error"
        assert error.message == "Test error"
        assert error.plugin_name is None

    def test_plugin_error_with_plugin_name(self) -> None:
        """Test PluginError with plugin name."""
        error = PluginError("Test error", plugin_name="test-plugin")
        assert str(error) == "[test-plugin] Test error"
        assert error.plugin_name == "test-plugin"

    def test_plugin_load_error(self) -> None:
        """Test PluginLoadError."""
        cause = ValueError("Original error")
        error = PluginLoadError("Load failed", plugin_name="test", cause=cause)
        assert str(error) == "[test] Load failed"
        assert error.__cause__ is cause

    def test_plugin_not_found_error(self) -> None:
        """Test PluginNotFoundError."""
        error = PluginNotFoundError("missing-plugin")
        assert "missing-plugin" in str(error)
        assert error.plugin_name == "missing-plugin"

    def test_plugin_initialization_error(self) -> None:
        """Test PluginInitializationError."""
        error = PluginInitializationError("Init failed", plugin_name="test")
        assert "[test]" in str(error)
        assert "Init failed" in str(error)


# =============================================================================
# Plugin Registry Tests
# =============================================================================


class TestPluginRegistry:
    """Tests for PluginRegistry class."""

    def test_register_plugin(self, registry: PluginRegistry) -> None:
        """Test registering a plugin."""
        plugin = SimpleTestPlugin()
        registry.register(plugin)
        assert "test-command" in registry
        assert len(registry) == 1

    def test_register_replaces_existing(self, registry: PluginRegistry) -> None:
        """Test that registering replaces existing plugin."""
        plugin1 = SimpleTestPlugin()
        plugin2 = SimpleTestPlugin()
        registry.register(plugin1)
        registry.register(plugin2)
        assert len(registry) == 1
        assert registry.get("test-command") is plugin2

    def test_register_empty_name_raises(self, registry: PluginRegistry) -> None:
        """Test that registering with empty name raises."""
        plugin = MagicMock()
        plugin.name = ""
        with pytest.raises(PluginError, match="cannot be empty"):
            registry.register(plugin)

    def test_unregister_plugin(self, registry: PluginRegistry) -> None:
        """Test unregistering a plugin."""
        plugin = SimpleTestPlugin()
        registry.register(plugin)
        registry.unregister("test-command")
        assert "test-command" not in registry

    def test_unregister_not_found_raises(self, registry: PluginRegistry) -> None:
        """Test unregistering non-existent plugin raises."""
        with pytest.raises(PluginNotFoundError):
            registry.unregister("non-existent")

    def test_get_plugin(self, registry: PluginRegistry) -> None:
        """Test getting a plugin by name."""
        plugin = SimpleTestPlugin()
        registry.register(plugin)
        assert registry.get("test-command") is plugin

    def test_get_not_found_raises(self, registry: PluginRegistry) -> None:
        """Test getting non-existent plugin raises."""
        with pytest.raises(PluginNotFoundError):
            registry.get("non-existent")

    def test_get_optional_returns_none(self, registry: PluginRegistry) -> None:
        """Test get_optional returns None for non-existent plugin."""
        assert registry.get_optional("non-existent") is None

    def test_get_optional_returns_plugin(self, registry: PluginRegistry) -> None:
        """Test get_optional returns plugin when found."""
        plugin = SimpleTestPlugin()
        registry.register(plugin)
        assert registry.get_optional("test-command") is plugin

    def test_has_plugin(self, registry: PluginRegistry) -> None:
        """Test has method."""
        plugin = SimpleTestPlugin()
        registry.register(plugin)
        assert registry.has("test-command") is True
        assert registry.has("non-existent") is False

    def test_contains(self, registry: PluginRegistry) -> None:
        """Test __contains__ method."""
        plugin = SimpleTestPlugin()
        registry.register(plugin)
        assert "test-command" in registry
        assert "non-existent" not in registry

    def test_len(self, registry: PluginRegistry) -> None:
        """Test __len__ method."""
        assert len(registry) == 0
        registry.register(SimpleTestPlugin())
        assert len(registry) == 1

    def test_iter(self, registry: PluginRegistry) -> None:
        """Test __iter__ method."""
        plugin = SimpleTestPlugin()
        registry.register(plugin)
        plugins = list(registry)
        assert plugins == [plugin]

    def test_names_property(self, registry: PluginRegistry) -> None:
        """Test names property returns sorted names."""
        plugin = SimpleTestPlugin()
        registry.register(plugin)
        assert registry.names == ["test-command"]

    def test_plugins_property(self, registry: PluginRegistry) -> None:
        """Test plugins property returns sorted plugins."""
        plugin = SimpleTestPlugin()
        registry.register(plugin)
        assert registry.plugins == [plugin]

    def test_initialize_plugin(
        self, registry: PluginRegistry, plugin_context: PluginContext
    ) -> None:
        """Test initializing a plugin."""
        plugin = SimpleTestPlugin()
        registry.register(plugin)
        registry.initialize("test-command", plugin_context)
        assert "test-command" in registry._initialized

    def test_initialize_not_found_raises(
        self, registry: PluginRegistry, plugin_context: PluginContext
    ) -> None:
        """Test initializing non-existent plugin raises."""
        with pytest.raises(PluginNotFoundError):
            registry.initialize("non-existent", plugin_context)

    def test_initialize_already_initialized_is_noop(
        self, registry: PluginRegistry, plugin_context: PluginContext
    ) -> None:
        """Test initializing already initialized plugin is a no-op."""
        plugin = SimpleTestPlugin()
        registry.register(plugin)
        registry.initialize("test-command", plugin_context)
        # Should not raise, just return
        registry.initialize("test-command", plugin_context)

    def test_initialize_failure_raises(
        self, registry: PluginRegistry, plugin_context: PluginContext
    ) -> None:
        """Test initialization failure raises PluginInitializationError."""
        plugin = FailingInitPlugin()
        registry.register(plugin)
        with pytest.raises(PluginInitializationError):
            registry.initialize("failing-init", plugin_context)

    def test_initialize_all(
        self, registry: PluginRegistry, plugin_context: PluginContext
    ) -> None:
        """Test initializing all plugins."""
        plugin1 = SimpleTestPlugin()
        registry.register(plugin1)
        failed = registry.initialize_all(plugin_context)
        assert failed == []
        assert "test-command" in registry._initialized

    def test_initialize_all_with_failures(
        self, registry: PluginRegistry, plugin_context: PluginContext
    ) -> None:
        """Test initialize_all returns failed plugins."""
        plugin1 = SimpleTestPlugin()
        plugin2 = FailingInitPlugin()
        registry.register(plugin1)
        registry.register(plugin2)
        failed = registry.initialize_all(plugin_context)
        assert "failing-init" in failed
        assert "test-command" in registry._initialized

    def test_cleanup_plugin(
        self, registry: PluginRegistry, plugin_context: PluginContext
    ) -> None:
        """Test cleaning up a plugin."""
        plugin = SimpleTestPlugin()
        registry.register(plugin)
        registry.initialize("test-command", plugin_context)
        registry.cleanup("test-command")
        assert "test-command" not in registry._initialized

    def test_cleanup_not_initialized_is_noop(
        self, registry: PluginRegistry
    ) -> None:
        """Test cleaning up non-initialized plugin is a no-op."""
        plugin = SimpleTestPlugin()
        registry.register(plugin)
        # Should not raise
        registry.cleanup("test-command")

    def test_cleanup_not_found_raises(self, registry: PluginRegistry) -> None:
        """Test cleaning up non-existent plugin raises."""
        with pytest.raises(PluginNotFoundError):
            registry.cleanup("non-existent")

    def test_cleanup_all(
        self, registry: PluginRegistry, plugin_context: PluginContext
    ) -> None:
        """Test cleaning up all plugins."""
        plugin = SimpleTestPlugin()
        registry.register(plugin)
        registry.initialize("test-command", plugin_context)
        failed = registry.cleanup_all()
        assert failed == []
        assert "test-command" not in registry._initialized

    def test_clear(
        self, registry: PluginRegistry, plugin_context: PluginContext
    ) -> None:
        """Test clearing the registry."""
        plugin = SimpleTestPlugin()
        registry.register(plugin)
        registry.initialize("test-command", plugin_context)
        registry.clear()
        assert len(registry) == 0
        assert len(registry._initialized) == 0


# =============================================================================
# Global Registry Tests
# =============================================================================


class TestGlobalRegistry:
    """Tests for global registry functions."""

    def test_get_registry_creates_singleton(self) -> None:
        """Test get_registry creates and returns singleton."""
        registry1 = get_registry()
        registry2 = get_registry()
        assert registry1 is registry2

    def test_register_plugin_uses_global(self) -> None:
        """Test register_plugin uses global registry."""
        # Note: Global registry may already have plugins from pr_commands import
        plugin = SimpleTestPlugin()
        register_plugin(plugin)
        registry = get_registry()
        assert "test-command" in registry
        # Clean up
        if "test-command" in registry:
            registry.unregister("test-command")

    def test_reset_registry_clears_global(self) -> None:
        """Test reset_registry clears the global registry."""
        # Save reference to current registry
        from gitweave.plugins import registry as registry_module
        original_registry = registry_module._registry

        # Register a test plugin
        plugin = SimpleTestPlugin()
        register_plugin(plugin)
        assert "test-command" in get_registry()

        # Reset
        reset_registry()

        # Get fresh registry - should not have our test plugin
        new_registry = get_registry()
        assert "test-command" not in new_registry

        # Restore for other tests (need to re-load plugins)
        registry_module._registry = original_registry


# =============================================================================
# Plugin Loader Tests
# =============================================================================


class TestPluginLoader:
    """Tests for PluginLoader class."""

    def test_loader_discovers_builtin_plugins(self) -> None:
        """Test that loader discovers built-in plugins."""
        loader = PluginLoader(get_provider_builtin_plugins_dir("github"))
        plugins = loader.discover()
        # Should find all 9 built-in GitHub plugins
        plugin_names = [p.name for p in plugins]
        assert "create" in plugin_names
        assert "list" in plugin_names
        assert "merge" in plugin_names
        assert "checks" in plugin_names
        assert "describe" in plugin_names
        assert "edit" in plugin_names
        assert "open" in plugin_names
        assert "review-status" in plugin_names
        assert "review-tui" in plugin_names

    def test_loader_load_and_register(self) -> None:
        """Test load_and_register registers plugins."""
        loader = PluginLoader()
        names = loader.load_and_register()
        registry = get_registry()
        for name in names:
            assert name in registry

    def test_discover_plugins_convenience(self) -> None:
        """Test discover_plugins convenience function."""
        plugins = discover_plugins(get_provider_builtin_plugins_dir("github"))
        assert len(plugins) >= 9  # At least 9 built-in GitHub plugins

    def test_load_all_plugins_convenience(self) -> None:
        """Test load_all_plugins convenience function."""
        names = load_all_plugins(get_provider_builtin_plugins_dir("github"))
        assert len(names) >= 9
        registry = get_registry()
        for name in names:
            assert name in registry


# =============================================================================
# Individual Plugin Tests
# =============================================================================


class TestBuiltinPlugins:
    """Tests for built-in plugins."""

    def test_create_plugin_properties(self) -> None:
        """Test pr_create plugin properties."""
        from gitweave.providers.github.plugins.pr_create import plugin

        assert plugin.name == "create"
        assert "Create PRs" in plugin.description
        command = plugin.create_command()
        assert isinstance(command, click.Command)

    def test_list_plugin_properties(self) -> None:
        """Test pr_list plugin properties."""
        from gitweave.providers.github.plugins.pr_list import plugin

        assert plugin.name == "list"
        assert "List" in plugin.description
        command = plugin.create_command()
        assert isinstance(command, click.Command)

    def test_merge_plugin_properties(self) -> None:
        """Test pr_merge plugin properties."""
        from gitweave.providers.github.plugins.pr_merge import plugin

        assert plugin.name == "merge"
        assert "Merge" in plugin.description
        command = plugin.create_command()
        assert isinstance(command, click.Command)

    def test_checks_plugin_properties(self) -> None:
        """Test pr_checks plugin properties."""
        from gitweave.providers.github.plugins.pr_checks import plugin

        assert plugin.name == "checks"
        assert "CI/CD" in plugin.description or "check" in plugin.description.lower()
        command = plugin.create_command()
        assert isinstance(command, click.Command)

    def test_describe_plugin_properties(self) -> None:
        """Test pr_describe plugin properties."""
        from gitweave.providers.github.plugins.pr_describe import plugin

        assert plugin.name == "describe"
        assert "description" in plugin.description.lower()
        command = plugin.create_command()
        assert isinstance(command, click.Command)

    def test_edit_plugin_properties(self) -> None:
        """Test pr_edit plugin properties."""
        from gitweave.providers.github.plugins.pr_edit import plugin

        assert plugin.name == "edit"
        assert "Edit" in plugin.description
        command = plugin.create_command()
        assert isinstance(command, click.Command)

    def test_open_plugin_properties(self) -> None:
        """Test pr_open plugin properties."""
        from gitweave.providers.github.plugins.pr_open import plugin

        assert plugin.name == "open"
        assert "browser" in plugin.description.lower()
        command = plugin.create_command()
        assert isinstance(command, click.Command)

    def test_review_status_plugin_properties(self) -> None:
        """Test pr_review_status plugin properties."""
        from gitweave.providers.github.plugins.pr_review_status import plugin

        assert plugin.name == "review-status"
        assert "review" in plugin.description.lower() or "status" in plugin.description.lower()
        command = plugin.create_command()
        assert isinstance(command, click.Command)

    def test_review_tui_plugin_properties(self) -> None:
        """Test pr_review plugin properties."""
        from gitweave.providers.github.plugins.pr_review import plugin

        assert plugin.name == "review-tui"
        assert "TUI" in plugin.description
        command = plugin.create_command()
        assert isinstance(command, click.Command)


# =============================================================================
# Shared Helpers Tests
# =============================================================================


class TestSharedHelpers:
    """Tests for shared plugin helpers."""

    def test_parse_pr_reference_valid(self) -> None:
        """Test parsing valid PR reference."""
        from gitweave.providers.github.plugins.shared import parse_pr_reference

        repo, number = parse_pr_reference("api-service#123")
        assert repo == "api-service"
        assert number == 123

    def test_parse_pr_reference_no_repo(self) -> None:
        """Test parsing PR reference without repo."""
        from gitweave.providers.github.plugins.shared import parse_pr_reference

        repo, number = parse_pr_reference("#456")
        assert repo == ""
        assert number == 456

    def test_parse_pr_reference_invalid_format(self) -> None:
        """Test parsing invalid PR reference raises."""
        from gitweave.core.exceptions import ValidationError
        from gitweave.providers.github.plugins.shared import parse_pr_reference

        with pytest.raises(ValidationError, match="Invalid PR reference"):
            parse_pr_reference("no-hash-sign")

    def test_parse_pr_reference_invalid_number(self) -> None:
        """Test parsing PR reference with invalid number raises."""
        from gitweave.core.exceptions import ValidationError
        from gitweave.providers.github.plugins.shared import parse_pr_reference

        with pytest.raises(ValidationError, match="Invalid PR number"):
            parse_pr_reference("repo#abc")

    def test_parse_pr_reference_negative_number(self) -> None:
        """Test parsing PR reference with negative number raises."""
        from gitweave.core.exceptions import ValidationError
        from gitweave.providers.github.plugins.shared import parse_pr_reference

        with pytest.raises(ValidationError, match="must be positive"):
            parse_pr_reference("repo#-1")

    def test_parse_pr_reference_zero(self) -> None:
        """Test parsing PR reference with zero raises."""
        from gitweave.core.exceptions import ValidationError
        from gitweave.providers.github.plugins.shared import parse_pr_reference

        with pytest.raises(ValidationError, match="must be positive"):
            parse_pr_reference("repo#0")


# =============================================================================
# Integration Tests
# =============================================================================


class TestPluginIntegration:
    """Integration tests for plugin system."""

    def test_pr_commands_loads_all_plugins(self) -> None:
        """Test that the pr group loads all provider plugins."""
        from gitweave.cli.pr_router import pr_group

        # Commands load lazily from the active provider when Click lists them
        commands = pr_group.list_commands(click.Context(pr_group))
        expected_commands = [
            "create", "list", "merge", "checks", "describe",
            "edit", "open", "review-status", "review-tui"
        ]
        for cmd in expected_commands:
            assert cmd in commands, f"Command '{cmd}' not found in {commands}"

    def test_cli_pr_help_shows_all_commands(self, cli_runner: CliRunner) -> None:
        """Test that CLI pr help shows all commands."""
        from gitweave.cli import cli

        result = cli_runner.invoke(cli, ["pr", "--help"])
        assert result.exit_code == 0
        assert "create" in result.output
        assert "list" in result.output
        assert "merge" in result.output

    def test_cli_pr_create_help(self, cli_runner: CliRunner) -> None:
        """Test that pr create help works."""
        from gitweave.cli import cli

        result = cli_runner.invoke(cli, ["pr", "create", "--help"])
        assert result.exit_code == 0
        assert "--title" in result.output
        assert "--body" in result.output
        assert "--draft" in result.output

    def test_cli_pr_list_help(self, cli_runner: CliRunner) -> None:
        """Test that pr list help works."""
        from gitweave.cli import cli

        result = cli_runner.invoke(cli, ["pr", "list", "--help"])
        assert result.exit_code == 0

    def test_cli_pr_merge_help(self, cli_runner: CliRunner) -> None:
        """Test that pr merge help works."""
        from gitweave.cli import cli

        result = cli_runner.invoke(cli, ["pr", "merge", "--help"])
        assert result.exit_code == 0
        assert "--method" in result.output
        assert "squash" in result.output


# =============================================================================
# Multi-Directory Plugin Loading Tests
# =============================================================================


class TestMultiDirectoryPluginLoader:
    """Tests for multi-directory plugin loading functionality."""

    @pytest.fixture
    def temp_plugins_dir(self, tmp_path: Path) -> Path:
        """Create a temporary plugins directory."""
        plugins_dir = tmp_path / "plugins"
        plugins_dir.mkdir()
        return plugins_dir

    @pytest.fixture
    def create_test_plugin(self) -> callable:
        """Factory fixture to create test plugin files."""
        def _create_plugin(
            plugins_dir: Path,
            name: str,
            description: str = "Test plugin",
        ) -> Path:
            plugin_file = plugins_dir / f"pr_{name.replace('-', '_')}.py"
            plugin_content = f'''
"""Test plugin: {name}."""
from gitweave.plugins.base import BasePRCommandPlugin
import click

class TestPlugin(BasePRCommandPlugin):
    @property
    def name(self) -> str:
        return "{name}"

    @property
    def description(self) -> str:
        return "{description}"

    def create_command(self) -> click.Command:
        @click.command()
        def cmd():
            click.echo("{name} executed")
        return cmd

plugin = TestPlugin()
'''
            plugin_file.write_text(plugin_content)
            return plugin_file
        return _create_plugin

    def test_loader_with_single_directory(self, temp_plugins_dir: Path, create_test_plugin) -> None:
        """Test loader with a single directory."""
        create_test_plugin(temp_plugins_dir, "test-single")

        loader = PluginLoader(temp_plugins_dir)
        plugins = loader.discover()

        assert len(plugins) == 1
        assert plugins[0].name == "test-single"

    def test_loader_with_multiple_directories(self, tmp_path: Path, create_test_plugin) -> None:
        """Test loader with multiple directories."""
        dir1 = tmp_path / "plugins1"
        dir2 = tmp_path / "plugins2"
        dir1.mkdir()
        dir2.mkdir()

        create_test_plugin(dir1, "plugin-one")
        create_test_plugin(dir2, "plugin-two")

        loader = PluginLoader(plugins_dirs=[dir1, dir2])
        plugins = loader.discover()

        assert len(plugins) == 2
        names = [p.name for p in plugins]
        assert "plugin-one" in names
        assert "plugin-two" in names

    def test_loader_priority_order(self, tmp_path: Path, create_test_plugin) -> None:
        """Test that directories are processed in priority order."""
        high_priority = tmp_path / "high-priority"
        low_priority = tmp_path / "low-priority"
        high_priority.mkdir()
        low_priority.mkdir()

        # Create same-named plugin in both directories
        create_test_plugin(high_priority, "duplicate", "High priority version")
        create_test_plugin(low_priority, "duplicate", "Low priority version")

        loader = PluginLoader(plugins_dirs=[high_priority, low_priority])
        plugins = loader.discover()

        # Only one should be loaded (first wins)
        assert len(plugins) == 1
        assert plugins[0].name == "duplicate"
        assert plugins[0].description == "High priority version"

    def test_loader_duplicate_warning(self, tmp_path: Path, create_test_plugin, caplog) -> None:
        """Test that duplicate plugins log a warning."""
        dir1 = tmp_path / "dir1"
        dir2 = tmp_path / "dir2"
        dir1.mkdir()
        dir2.mkdir()

        create_test_plugin(dir1, "dup-plugin")
        create_test_plugin(dir2, "dup-plugin")

        loader = PluginLoader(plugins_dirs=[dir1, dir2])
        loader.discover()

        assert "Duplicate plugin name" in caplog.text
        assert "dup-plugin" in caplog.text

    def test_loader_handles_nonexistent_directory(self, tmp_path: Path, caplog) -> None:
        """Test that nonexistent directories are handled gracefully."""
        import logging

        caplog.set_level(logging.DEBUG)

        existing = tmp_path / "existing"
        nonexistent = tmp_path / "nonexistent"
        existing.mkdir()

        loader = PluginLoader(plugins_dirs=[existing, nonexistent])
        plugins = loader.discover()

        # Should not raise, should return empty list
        assert plugins == []
        # Non-existent directory should be logged at debug level
        assert "does not exist" in caplog.text or nonexistent.name in caplog.text

    def test_loader_isolates_errors(self, tmp_path: Path, create_test_plugin) -> None:
        """Test that one bad plugin doesn't break others."""
        plugins_dir = tmp_path / "plugins"
        plugins_dir.mkdir()

        # Create a good plugin
        create_test_plugin(plugins_dir, "good-plugin")

        # Create a bad plugin (syntax error)
        bad_plugin = plugins_dir / "pr_bad.py"
        bad_plugin.write_text("this is not valid python syntax {{{{")

        loader = PluginLoader(plugins_dir)
        plugins = loader.discover()

        # Good plugin should still be loaded
        assert len(plugins) == 1
        assert plugins[0].name == "good-plugin"

    def test_loader_backward_compatibility_plugins_dir_property(
        self, temp_plugins_dir: Path
    ) -> None:
        """Test that plugins_dir property works for backward compatibility."""
        loader = PluginLoader(temp_plugins_dir)
        assert loader.plugins_dir == temp_plugins_dir

        loader2 = PluginLoader(plugins_dirs=[temp_plugins_dir])
        assert loader2.plugins_dir == temp_plugins_dir

    def test_loader_with_empty_directories(self, tmp_path: Path) -> None:
        """Test loader with empty directories."""
        empty1 = tmp_path / "empty1"
        empty2 = tmp_path / "empty2"
        empty1.mkdir()
        empty2.mkdir()

        loader = PluginLoader(plugins_dirs=[empty1, empty2])
        plugins = loader.discover()

        assert plugins == []

    def test_loader_skips_non_plugin_files(self, temp_plugins_dir: Path) -> None:
        """Test that non-pr_*.py files are skipped."""
        # Create non-plugin files
        (temp_plugins_dir / "not_a_plugin.py").write_text("# not a plugin")
        (temp_plugins_dir / "helper.py").write_text("# helper")
        (temp_plugins_dir / "__init__.py").write_text("")
        (temp_plugins_dir / "pr_valid.txt").write_text("# not a python file")

        loader = PluginLoader(temp_plugins_dir)
        plugins = loader.discover()

        assert plugins == []

    def test_loader_load_and_register(self, tmp_path: Path, create_test_plugin) -> None:
        """Test load_and_register method."""
        plugins_dir = tmp_path / "plugins"
        plugins_dir.mkdir()
        create_test_plugin(plugins_dir, "registerable-plugin")

        loader = PluginLoader(plugins_dir)
        names = loader.load_and_register()

        assert "registerable-plugin" in names
        assert "registerable-plugin" in get_registry()

        # Clean up
        get_registry().unregister("registerable-plugin")


class TestMultiDirectoryConvenienceFunctions:
    """Tests for multi-directory convenience functions."""

    @pytest.fixture
    def temp_plugins_dir(self, tmp_path: Path) -> Path:
        """Create a temporary plugins directory."""
        plugins_dir = tmp_path / "plugins"
        plugins_dir.mkdir()
        return plugins_dir

    @pytest.fixture
    def create_test_plugin(self) -> callable:
        """Factory fixture to create test plugin files."""
        def _create_plugin(plugins_dir: Path, name: str) -> Path:
            plugin_file = plugins_dir / f"pr_{name.replace('-', '_')}.py"
            plugin_content = f'''
from gitweave.plugins.base import BasePRCommandPlugin
import click

class TestPlugin(BasePRCommandPlugin):
    @property
    def name(self) -> str:
        return "{name}"

    @property
    def description(self) -> str:
        return "Test"

    def create_command(self) -> click.Command:
        @click.command()
        def cmd():
            pass
        return cmd

plugin = TestPlugin()
'''
            plugin_file.write_text(plugin_content)
            return plugin_file
        return _create_plugin

    def test_discover_plugins_from_directories(
        self, tmp_path: Path, create_test_plugin
    ) -> None:
        """Test discover_plugins_from_directories function."""
        dir1 = tmp_path / "dir1"
        dir2 = tmp_path / "dir2"
        dir1.mkdir()
        dir2.mkdir()

        create_test_plugin(dir1, "func-test-one")
        create_test_plugin(dir2, "func-test-two")

        plugins = discover_plugins_from_directories([dir1, dir2])

        assert len(plugins) == 2
        names = [p.name for p in plugins]
        assert "func-test-one" in names
        assert "func-test-two" in names

    def test_load_plugins_from_directories(
        self, tmp_path: Path, create_test_plugin
    ) -> None:
        """Test load_plugins_from_directories function."""
        plugins_dir = tmp_path / "plugins"
        plugins_dir.mkdir()
        create_test_plugin(plugins_dir, "load-func-test")

        names = load_plugins_from_directories([plugins_dir])

        assert "load-func-test" in names

        # Clean up
        registry = get_registry()
        if "load-func-test" in registry:
            registry.unregister("load-func-test")

    def test_get_builtin_plugins_dir(self) -> None:
        """Test get_builtin_plugins_dir function."""
        builtin_dir = get_builtin_plugins_dir()

        assert builtin_dir.is_dir()
        assert builtin_dir.name == "plugins"
        assert "gitweave" in str(builtin_dir)

    def test_discover_all_plugins(self) -> None:
        """Test provider discovery returns built-in plugins plus generic ones."""
        plugins = discover_provider_plugins("github")

        # Should at least have built-in plugins
        assert len(plugins) >= 9
        names = [p.name for p in plugins]
        assert "create" in names
        assert "list" in names

    def test_load_all_configured_plugins(self) -> None:
        """Test load_all_configured_plugins function."""
        names = load_all_configured_plugins()

        # PR plugins live with their provider; every loaded name is registered
        registry = get_registry()
        for name in names:
            assert name in registry


class TestMultiDirectoryPluginLoaderClass:
    """Tests for the MultiDirectoryPluginLoader class."""

    def test_multi_loader_uses_discovery(self, monkeypatch) -> None:
        """Test that MultiDirectoryPluginLoader uses discover_plugin_directories."""
        from gitweave.core.config import clear_plugin_directories_cache

        clear_plugin_directories_cache()

        # Monkeypatch to avoid user directory issues
        monkeypatch.setattr(Path, "home", lambda: Path("/nonexistent"))

        loader = MultiDirectoryPluginLoader()

        # Should have at least the built-in directory
        assert len(loader.plugins_dirs) >= 1
        assert any("gitweave" in str(d) for d in loader.plugins_dirs)

    def test_multi_loader_with_config(self, tmp_path: Path, monkeypatch) -> None:
        """Test MultiDirectoryPluginLoader with config."""
        from gitweave.core.config import WorkspaceConfig, clear_plugin_directories_cache

        clear_plugin_directories_cache()
        monkeypatch.setattr(Path, "home", lambda: Path("/nonexistent"))

        config_dir = tmp_path / "config-plugins"
        config_dir.mkdir()

        config = WorkspaceConfig(
            version="1.0",
            repos={},
            suggestion_rules=[],
            pr_template="",
            plugin_paths=[str(config_dir)],
        )

        loader = MultiDirectoryPluginLoader(config)

        # Should include config directory
        assert config_dir.resolve() in loader.plugins_dirs

    def test_multi_loader_exclude_builtin(self, monkeypatch) -> None:
        """Test MultiDirectoryPluginLoader with include_builtin=False."""
        from gitweave.core.config import clear_plugin_directories_cache

        clear_plugin_directories_cache()
        monkeypatch.setattr(Path, "home", lambda: Path("/nonexistent"))

        loader = MultiDirectoryPluginLoader(include_builtin=False)

        # Should not have built-in directory
        builtin = get_builtin_plugins_dir().resolve()
        assert builtin not in loader.plugins_dirs


class TestPluginModuleNameGeneration:
    """Tests for plugin module name generation."""

    def test_builtin_plugin_module_name(self, tmp_path: Path) -> None:
        """Test that built-in plugins use standard namespace."""
        builtin_dir = get_provider_builtin_plugins_dir("github")

        loader = PluginLoader(builtin_dir)
        plugin_file = builtin_dir / "pr_create.py"

        module_name = loader._generate_module_name(plugin_file, builtin_dir)

        assert module_name == "gitweave.providers.github.plugins.pr_create"

    def test_external_plugin_module_name(self, tmp_path: Path) -> None:
        """Test that external plugins use unique namespace."""
        external_dir = tmp_path / "external-plugins"
        external_dir.mkdir()

        loader = PluginLoader(external_dir)
        plugin_file = external_dir / "pr_custom.py"

        module_name = loader._generate_module_name(plugin_file, external_dir)

        assert module_name.startswith("gitweave_plugins_")
        assert module_name.endswith(".pr_custom")
        # Namespace should be different from built-in
        assert "gitweave.plugins" not in module_name

    def test_different_dirs_different_namespaces(self, tmp_path: Path) -> None:
        """Test that different directories get different namespaces."""
        dir1 = tmp_path / "plugins1"
        dir2 = tmp_path / "plugins2"
        dir1.mkdir()
        dir2.mkdir()

        loader1 = PluginLoader(dir1)
        loader2 = PluginLoader(dir2)

        name1 = loader1._generate_module_name(dir1 / "pr_test.py", dir1)
        name2 = loader2._generate_module_name(dir2 / "pr_test.py", dir2)

        # Same file stem but different directories = different namespaces
        assert name1 != name2
        assert name1.endswith(".pr_test")
        assert name2.endswith(".pr_test")


class TestPluginErrorIsolation:
    """Tests for plugin error isolation."""

    @pytest.fixture
    def plugins_dir(self, tmp_path: Path) -> Path:
        """Create a temporary plugins directory."""
        plugins_dir = tmp_path / "plugins"
        plugins_dir.mkdir()
        return plugins_dir

    def test_import_error_isolated(self, plugins_dir: Path, caplog) -> None:
        """Test that import errors are isolated."""
        # Create a plugin with import error
        bad_plugin = plugins_dir / "pr_import_error.py"
        bad_plugin.write_text("import nonexistent_module_12345")

        # Create a good plugin
        good_plugin = plugins_dir / "pr_good.py"
        good_plugin.write_text('''
from gitweave.plugins.base import BasePRCommandPlugin
import click

class GoodPlugin(BasePRCommandPlugin):
    @property
    def name(self) -> str:
        return "good"

    @property
    def description(self) -> str:
        return "Good"

    def create_command(self) -> click.Command:
        @click.command()
        def cmd():
            pass
        return cmd

plugin = GoodPlugin()
''')

        loader = PluginLoader(plugins_dir)
        plugins = loader.discover()

        # Good plugin should still be loaded
        assert len(plugins) == 1
        assert plugins[0].name == "good"
        assert "Failed to load plugin" in caplog.text

    def test_factory_error_isolated(self, plugins_dir: Path, caplog) -> None:
        """Test that factory errors are isolated."""
        # Create a plugin with failing factory
        bad_plugin = plugins_dir / "pr_bad_factory.py"
        bad_plugin.write_text('''
def create_plugin():
    raise RuntimeError("Factory failed!")
''')

        # Create a good plugin
        good_plugin = plugins_dir / "pr_good_factory.py"
        good_plugin.write_text('''
from gitweave.plugins.base import BasePRCommandPlugin
import click

class GoodPlugin(BasePRCommandPlugin):
    @property
    def name(self) -> str:
        return "good-factory"

    @property
    def description(self) -> str:
        return "Good"

    def create_command(self) -> click.Command:
        @click.command()
        def cmd():
            pass
        return cmd

plugin = GoodPlugin()
''')

        loader = PluginLoader(plugins_dir)
        plugins = loader.discover()

        # Good plugin should still be loaded
        assert len(plugins) == 1
        assert plugins[0].name == "good-factory"

    def test_invalid_plugin_type_isolated(self, plugins_dir: Path, caplog) -> None:
        """Test that invalid plugin types are handled."""
        # Create a plugin with invalid type
        bad_plugin = plugins_dir / "pr_invalid_type.py"
        bad_plugin.write_text('plugin = "not a plugin instance"')

        # Create a good plugin
        good_plugin = plugins_dir / "pr_valid_type.py"
        good_plugin.write_text('''
from gitweave.plugins.base import BasePRCommandPlugin
import click

class ValidPlugin(BasePRCommandPlugin):
    @property
    def name(self) -> str:
        return "valid-type"

    @property
    def description(self) -> str:
        return "Valid"

    def create_command(self) -> click.Command:
        @click.command()
        def cmd():
            pass
        return cmd

plugin = ValidPlugin()
''')

        loader = PluginLoader(plugins_dir)
        plugins = loader.discover()

        # Valid plugin should still be loaded
        assert len(plugins) == 1
        assert plugins[0].name == "valid-type"
        assert "not a PRCommandPlugin" in caplog.text
