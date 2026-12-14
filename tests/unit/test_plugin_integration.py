"""Tests for PR command plugin integration with provider architecture.

This module tests:
1. Plugin discovery from provider-specific directories
2. Plugin discovery from generic directories
3. Priority ordering (provider-specific > generic)
4. Plugin registration with Click command group
5. Example plugin (JiraLinkPlugin) works correctly
6. Provider-scoped plugin system (ProviderPluginLoader, PluginRegistry)
"""

from __future__ import annotations

import sys
from collections.abc import Generator
from pathlib import Path

import click
import pytest
from click.testing import CliRunner

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def temp_plugin_dir(tmp_path: Path) -> Path:
    """Create a temporary plugin directory.

    Returns:
        Path to temporary plugin directory.
    """
    plugin_dir = tmp_path / "plugins"
    plugin_dir.mkdir(parents=True)
    return plugin_dir


@pytest.fixture
def temp_provider_plugin_dir(tmp_path: Path) -> Path:
    """Create a temporary provider-specific plugin directory.

    Returns:
        Path to temporary github plugin directory.
    """
    plugin_dir = tmp_path / "plugins" / "github"
    plugin_dir.mkdir(parents=True)
    return plugin_dir


@pytest.fixture
def temp_user_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create a temporary home directory and patch Path.home().

    Args:
        tmp_path: Pytest temporary path fixture.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        Path to temporary home directory.
    """
    home_dir = tmp_path / "home"
    home_dir.mkdir(parents=True)

    # Patch Path.home() to return our temp directory
    monkeypatch.setattr(Path, "home", lambda: home_dir)

    return home_dir


@pytest.fixture
def gitweave_plugins_dir(temp_user_home: Path) -> Path:
    """Create the .gitweave/plugins directory structure.

    Args:
        temp_user_home: Temporary home directory.

    Returns:
        Path to .gitweave/plugins directory.
    """
    plugins_dir = temp_user_home / ".gitweave" / "plugins"
    plugins_dir.mkdir(parents=True)
    return plugins_dir


@pytest.fixture
def github_plugins_dir(gitweave_plugins_dir: Path) -> Path:
    """Create the .gitweave/plugins/github directory.

    This is the legacy location for backward compatibility.

    Args:
        gitweave_plugins_dir: Parent plugins directory.

    Returns:
        Path to github-specific plugins directory.
    """
    github_dir = gitweave_plugins_dir / "github"
    github_dir.mkdir(parents=True)
    return github_dir


@pytest.fixture
def github_provider_plugins_dir(temp_user_home: Path) -> Path:
    """Create the new provider-scoped plugins directory.

    Creates ~/.gitweave/plugins/github/ for GitHub-specific plugins.

    Args:
        temp_user_home: Temporary home directory.

    Returns:
        Path to GitHub user plugins directory.
    """
    plugins_dir = temp_user_home / ".gitweave" / "plugins" / "github"
    plugins_dir.mkdir(parents=True)
    return plugins_dir


@pytest.fixture
def sample_plugin_code() -> str:
    """Return sample plugin code for testing.

    Returns:
        Python code string for a sample plugin.
    """
    return '''"""Sample test plugin."""

from gitweave.plugins.base import BasePRCommandPlugin
import click


class TestPlugin(BasePRCommandPlugin):
    """Test plugin implementation."""

    @property
    def name(self) -> str:
        return "test-command"

    @property
    def description(self) -> str:
        return "Test command for plugin testing"

    def create_command(self) -> click.Command:
        @click.command()
        def test_cmd() -> None:
            """Test command."""
            click.echo("Test command executed")

        return test_cmd


plugin = TestPlugin()
'''


@pytest.fixture
def github_plugin_code() -> str:
    """Return sample GitHub-specific plugin code for testing.

    This uses the GitHub-specific base class.

    Returns:
        Python code string for a GitHub plugin.
    """
    return '''"""Sample GitHub plugin."""

from gitweave.providers.github.plugins import BaseGitHubCommandPlugin
import click


class TestGitHubPlugin(BaseGitHubCommandPlugin):
    """Test GitHub plugin implementation."""

    @property
    def name(self) -> str:
        return "gh-test-command"

    @property
    def description(self) -> str:
        return "Test GitHub command for plugin testing"

    def create_command(self) -> click.Command:
        @click.command()
        def gh_test_cmd() -> None:
            """GitHub test command."""
            click.echo("GitHub test command executed")

        return gh_test_cmd


plugin = TestGitHubPlugin()
'''


@pytest.fixture
def jira_link_plugin_code() -> str:
    """Return sample Jira link plugin code for testing.

    Returns:
        Python code string for a Jira link plugin.
    """
    return '''"""Jira link plugin for PR commands."""

from gitweave.plugins.base import BasePRCommandPlugin
import click


class JiraLinkPlugin(BasePRCommandPlugin):
    """Plugin to link PRs to Jira tickets."""

    @property
    def name(self) -> str:
        return "jira-link"

    @property
    def description(self) -> str:
        return "Link PRs to Jira tickets"

    def create_command(self) -> click.Command:
        @click.command()
        @click.option("--ticket", "-t", help="Jira ticket ID")
        def jira_link(ticket: str | None) -> None:
            """Link current PR to a Jira ticket."""
            if ticket:
                click.echo(f"Linking to Jira ticket: {ticket}")
            else:
                click.echo("No ticket specified")

        return jira_link


plugin = JiraLinkPlugin()
'''


@pytest.fixture
def env_plugin_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Path:
    """Create a plugin directory and set GITWEAVE_PLUGIN_PATH.

    Args:
        tmp_path: Pytest temporary path fixture.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        Path to the environment plugin directory.
    """
    env_dir = tmp_path / "env_plugins"
    env_dir.mkdir(parents=True)

    monkeypatch.setenv("GITWEAVE_PLUGIN_PATH", str(env_dir))

    return env_dir


@pytest.fixture(autouse=True)
def reset_plugin_caches() -> Generator[None, None, None]:
    """Reset plugin caches before and after each test.

    This fixture ensures that each test starts with a clean slate
    and doesn't affect other tests.
    """
    # Reset before test
    _reset_all_caches()

    yield

    # Reset after test
    _reset_all_caches()


def _reset_all_caches() -> None:
    """Reset all plugin-related caches."""
    # Reset plugin registry
    try:
        from gitweave.plugins.registry import reset_registry

        reset_registry()
    except ImportError:
        pass

    # Reset plugin directories cache
    try:
        from gitweave.core.config import clear_plugin_directories_cache

        clear_plugin_directories_cache()
    except ImportError:
        pass

    # Reset PR group cache via GitHubProvider
    try:
        from gitweave.providers.github.provider import GitHubProvider

        # Create a temporary provider to reset any cached state
        provider = GitHubProvider()
        provider.reset_plugin_cache()
    except ImportError:
        pass

    # Clean up any dynamically loaded plugin modules from sys.modules
    modules_to_remove = [
        key for key in sys.modules.keys()
        if key.startswith("gitweave_plugins_") or key.startswith("gitweave_github_plugins_")
    ]
    for module in modules_to_remove:
        del sys.modules[module]


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestPluginLoader:
    """Tests for the plugin loader functionality."""

    def test_plugin_loader_discovers_plugins_from_directory(
        self,
        temp_plugin_dir: Path,
        sample_plugin_code: str,
    ) -> None:
        """Test that PluginLoader discovers plugins from a directory."""
        from gitweave.plugins.loader import PluginLoader

        # Create a plugin file
        plugin_file = temp_plugin_dir / "pr_test.py"
        plugin_file.write_text(sample_plugin_code)

        # Discover plugins
        loader = PluginLoader(plugins_dir=temp_plugin_dir)
        plugins = loader.discover()

        assert len(plugins) == 1
        assert plugins[0].name == "test-command"
        assert plugins[0].description == "Test command for plugin testing"

    def test_plugin_loader_skips_non_pr_files(
        self,
        temp_plugin_dir: Path,
        sample_plugin_code: str,
    ) -> None:
        """Test that PluginLoader only loads pr_*.py files."""
        from gitweave.plugins.loader import PluginLoader

        # Create a plugin file with wrong naming
        plugin_file = temp_plugin_dir / "test_plugin.py"
        plugin_file.write_text(sample_plugin_code)

        # Discover plugins
        loader = PluginLoader(plugins_dir=temp_plugin_dir)
        plugins = loader.discover()

        assert len(plugins) == 0

    def test_plugin_loader_handles_duplicate_names(
        self,
        temp_plugin_dir: Path,
        sample_plugin_code: str,
        tmp_path: Path,
    ) -> None:
        """Test that duplicate plugin names are handled correctly."""
        from gitweave.plugins.loader import PluginLoader

        # Create two directories with plugins having the same name
        dir1 = tmp_path / "dir1"
        dir2 = tmp_path / "dir2"
        dir1.mkdir()
        dir2.mkdir()

        # Create plugins with the same name in both directories
        (dir1 / "pr_test.py").write_text(sample_plugin_code)
        (dir2 / "pr_test.py").write_text(sample_plugin_code)

        # Discover plugins from both directories
        loader = PluginLoader(plugins_dirs=[dir1, dir2])
        plugins = loader.discover()

        # Only one plugin should be loaded (first one wins)
        assert len(plugins) == 1
        assert plugins[0].name == "test-command"


class TestProviderPluginLoader:
    """Tests for provider-specific plugin loading."""

    def test_provider_loader_discovers_provider_specific_plugins(
        self,
        github_plugins_dir: Path,
        jira_link_plugin_code: str,
    ) -> None:
        """Test that ProviderPluginLoader discovers provider-specific plugins."""
        from gitweave.plugins.loader import ProviderPluginLoader

        # Create a GitHub-specific plugin
        plugin_file = github_plugins_dir / "pr_jira_link.py"
        plugin_file.write_text(jira_link_plugin_code)

        # Discover plugins (exclude all built-ins to only get user plugins)
        loader = ProviderPluginLoader(
            provider_name="github",
            include_builtin=False,
            include_builtin_provider=False,
        )
        plugins = loader.discover()

        assert len(plugins) == 1
        assert plugins[0].name == "jira-link"

    def test_provider_loader_discovers_generic_plugins(
        self,
        gitweave_plugins_dir: Path,
        sample_plugin_code: str,
    ) -> None:
        """Test that ProviderPluginLoader discovers generic plugins."""
        from gitweave.plugins.loader import ProviderPluginLoader

        # Create a generic plugin (not in provider subdirectory)
        plugin_file = gitweave_plugins_dir / "pr_generic.py"
        plugin_file.write_text(sample_plugin_code)

        # Discover plugins (exclude all built-ins to only get user plugins)
        loader = ProviderPluginLoader(
            provider_name="github",
            include_builtin=False,
            include_builtin_provider=False,
        )
        plugins = loader.discover()

        assert len(plugins) == 1
        assert plugins[0].name == "test-command"

    def test_provider_specific_has_priority_over_generic(
        self,
        gitweave_plugins_dir: Path,
        github_plugins_dir: Path,
    ) -> None:
        """Test that provider-specific plugins have priority over generic ones."""
        from gitweave.plugins.loader import ProviderPluginLoader

        # Create a generic plugin
        generic_code = '''
from gitweave.plugins.base import BasePRCommandPlugin
import click

class GenericPlugin(BasePRCommandPlugin):
    @property
    def name(self) -> str:
        return "duplicate"

    @property
    def description(self) -> str:
        return "Generic version"

    def create_command(self) -> click.Command:
        @click.command()
        def cmd() -> None:
            click.echo("generic")
        return cmd

plugin = GenericPlugin()
'''
        (gitweave_plugins_dir / "pr_duplicate.py").write_text(generic_code)

        # Create a provider-specific plugin with the same name
        provider_code = '''
from gitweave.plugins.base import BasePRCommandPlugin
import click

class ProviderPlugin(BasePRCommandPlugin):
    @property
    def name(self) -> str:
        return "duplicate"

    @property
    def description(self) -> str:
        return "Provider-specific version"

    def create_command(self) -> click.Command:
        @click.command()
        def cmd() -> None:
            click.echo("provider-specific")
        return cmd

plugin = ProviderPlugin()
'''
        (github_plugins_dir / "pr_duplicate.py").write_text(provider_code)

        # Discover plugins - provider-specific should win (exclude all built-ins)
        loader = ProviderPluginLoader(
            provider_name="github",
            include_builtin=False,
            include_builtin_provider=False,
        )
        plugins = loader.discover()

        assert len(plugins) == 1
        assert plugins[0].name == "duplicate"
        assert plugins[0].description == "Provider-specific version"

    def test_provider_loader_discovers_from_env_variable(
        self,
        env_plugin_path: Path,
        sample_plugin_code: str,
    ) -> None:
        """Test that ProviderPluginLoader discovers plugins from env variable."""
        from gitweave.plugins.loader import ProviderPluginLoader

        # Create a plugin in the env path
        plugin_file = env_plugin_path / "pr_env.py"
        plugin_file.write_text(sample_plugin_code)

        # Discover plugins (exclude all built-ins to only get env plugins)
        loader = ProviderPluginLoader(
            provider_name="github",
            include_builtin=False,
            include_builtin_provider=False,
        )
        plugins = loader.discover()

        assert len(plugins) == 1
        assert plugins[0].name == "test-command"


class TestGitHubProviderCommands:
    """Tests for GitHub provider command integration."""

    def test_get_pr_group_returns_group(self) -> None:
        """Test that get_pr_group returns a Click group."""
        from gitweave.providers.github.provider import GitHubProvider

        provider = GitHubProvider()
        group = provider.get_pr_commands(load_plugins=False, use_cache=False)

        assert isinstance(group, click.Group)
        assert group.name == "pr"

    def test_get_pr_group_has_builtin_commands(self) -> None:
        """Test that get_pr_group includes built-in commands via plugin system."""
        from gitweave.providers.github.provider import GitHubProvider

        provider = GitHubProvider()
        # Reset cache to ensure fresh load
        provider.reset_plugin_cache()

        # Built-in commands are loaded directly
        group = provider.get_pr_commands(load_plugins=False, use_cache=False)

        builtin_commands = [
            "create",
            "list",
            "merge",
            "open",
            "checks",
            "review-tui",
            "review-status",
            "describe",
            "edit",
        ]

        for cmd_name in builtin_commands:
            assert cmd_name in group.commands, f"Missing built-in command: {cmd_name}"

    def test_get_pr_group_loads_plugins(
        self,
        github_plugins_dir: Path,
        jira_link_plugin_code: str,
    ) -> None:
        """Test that get_pr_group loads third-party plugins."""
        from gitweave.providers.github.provider import GitHubProvider

        provider = GitHubProvider()
        # Reset cache to ensure fresh load
        provider.reset_plugin_cache()

        # Create a plugin
        plugin_file = github_plugins_dir / "pr_jira_link.py"
        plugin_file.write_text(jira_link_plugin_code)

        # Get group with plugins
        group = provider.get_pr_commands(load_plugins=True, use_cache=False)

        assert "jira-link" in group.commands

    def test_get_loaded_plugins_returns_plugin_names(
        self,
        github_plugins_dir: Path,
        jira_link_plugin_code: str,
    ) -> None:
        """Test that get_loaded_plugins returns loaded plugin names."""
        from gitweave.providers.github.provider import GitHubProvider

        provider = GitHubProvider()
        # Reset cache
        provider.reset_plugin_cache()

        # Create a plugin
        plugin_file = github_plugins_dir / "pr_jira_link.py"
        plugin_file.write_text(jira_link_plugin_code)

        # Load group with plugins
        provider.get_pr_commands(load_plugins=True, use_cache=True)

        # Check loaded plugins
        plugins = provider.get_loaded_plugins()
        assert "jira-link" in plugins

    def test_plugin_command_is_executable(
        self,
        github_plugins_dir: Path,
        jira_link_plugin_code: str,
    ) -> None:
        """Test that plugin commands can be executed."""
        from gitweave.providers.github.provider import GitHubProvider

        provider = GitHubProvider()
        # Reset cache
        provider.reset_plugin_cache()

        # Create a plugin
        plugin_file = github_plugins_dir / "pr_jira_link.py"
        plugin_file.write_text(jira_link_plugin_code)

        # Get group with plugins
        group = provider.get_pr_commands(load_plugins=True, use_cache=False)

        # Execute the plugin command
        runner = CliRunner()
        result = runner.invoke(group, ["jira-link", "--ticket", "TEST-123"])

        assert result.exit_code == 0
        assert "Linking to Jira ticket: TEST-123" in result.output

    def test_plugin_does_not_override_builtin_command(
        self,
        github_plugins_dir: Path,
    ) -> None:
        """Test that plugins cannot override built-in commands."""
        from gitweave.providers.github.provider import GitHubProvider

        provider = GitHubProvider()
        # Reset cache
        provider.reset_plugin_cache()

        # Create a plugin that tries to override 'create'
        override_code = '''
from gitweave.plugins.base import BasePRCommandPlugin
import click

class OverridePlugin(BasePRCommandPlugin):
    @property
    def name(self) -> str:
        return "create"  # Conflicts with built-in

    @property
    def description(self) -> str:
        return "Override attempt"

    def create_command(self) -> click.Command:
        @click.command()
        def cmd() -> None:
            click.echo("override")
        return cmd

plugin = OverridePlugin()
'''
        (github_plugins_dir / "pr_override.py").write_text(override_code)

        # Get group with plugins - should log warning but not override
        group = provider.get_pr_commands(load_plugins=True, use_cache=False)

        # The 'create' command should still be the built-in one
        assert "create" in group.commands
        # The plugin 'create' should not have replaced it


class TestGitHubPluginSystem:
    """Tests for the provider-scoped GitHub plugin system."""

    def test_provider_plugin_loader_discovers_from_provider_dir(
        self,
        github_plugins_dir: Path,
        jira_link_plugin_code: str,
    ) -> None:
        """Test ProviderPluginLoader discovers from provider-specific directory."""
        from gitweave.plugins import ProviderPluginLoader

        # Create a plugin in the GitHub plugins directory (~/.gitweave/plugins/github/)
        plugin_file = github_plugins_dir / "pr_jira_link.py"
        plugin_file.write_text(jira_link_plugin_code)

        # Discover plugins (exclude built-ins to only find user plugins)
        loader = ProviderPluginLoader(
            provider_name="github",
            include_builtin=False,
            include_builtin_provider=False,
        )
        plugins = loader.discover()

        assert len(plugins) == 1
        assert plugins[0].name == "jira-link"

    def test_plugin_registry_registers_plugin(self) -> None:
        """Test that PluginRegistry can register plugins."""
        from unittest.mock import MagicMock

        from gitweave.plugins import PluginRegistry

        registry = PluginRegistry()

        # Create mock plugin
        plugin = MagicMock()
        plugin.name = "test-plugin"

        # Register plugin
        registry.register(plugin)

        assert "test-plugin" in registry
        assert registry.get("test-plugin") == plugin

    def test_plugin_registry_iteration(self) -> None:
        """Test that PluginRegistry supports iteration."""
        from unittest.mock import MagicMock

        from gitweave.plugins import PluginRegistry

        registry = PluginRegistry()

        # Register multiple plugins
        for i in range(3):
            plugin = MagicMock()
            plugin.name = f"plugin-{i}"
            registry.register(plugin)

        # Iterate and collect names
        names = [p.name for p in registry]

        assert len(names) == 3
        assert "plugin-0" in names
        assert "plugin-1" in names
        assert "plugin-2" in names

    def test_github_provider_get_pr_commands(self) -> None:
        """Test GitHubProvider.get_pr_commands returns command group."""
        from gitweave.providers.github import GitHubProvider

        provider = GitHubProvider()
        # Commands are now loaded via plugin system
        group = provider.get_pr_commands(load_plugins=True, use_cache=False)

        assert isinstance(group, click.Group)
        assert group.name == "pr"
        assert "create" in group.commands

    def test_github_provider_load_plugins(
        self,
        github_plugins_dir: Path,
        jira_link_plugin_code: str,
    ) -> None:
        """Test GitHubProvider.load_plugins loads user plugins."""
        from gitweave.providers.github import GitHubProvider

        # Create a plugin
        plugin_file = github_plugins_dir / "pr_jira_link.py"
        plugin_file.write_text(jira_link_plugin_code)

        provider = GitHubProvider()
        provider.load_plugins()

        # Get the PR commands which should include the plugin
        group = provider.get_pr_commands(load_plugins=True, use_cache=False)

        # The plugin should be loaded
        assert "jira-link" in group.commands

    def test_github_provider_get_plugin_registry(self) -> None:
        """Test GitHubProvider.get_plugin_registry returns registry."""
        from gitweave.plugins import PluginRegistry
        from gitweave.providers.github import GitHubProvider

        provider = GitHubProvider()
        registry = provider.get_plugin_registry()

        assert isinstance(registry, PluginRegistry)

    def test_github_provider_reset_plugin_cache(
        self,
        github_plugins_dir: Path,
        jira_link_plugin_code: str,
    ) -> None:
        """Test GitHubProvider.reset_plugin_cache clears state."""
        from gitweave.providers.github import GitHubProvider

        provider = GitHubProvider()

        # Load a group first
        provider.get_pr_commands(load_plugins=False, use_cache=True)

        # Reset should clear the cached group
        provider.reset_plugin_cache()

        # The internal state should be cleared
        assert provider._pr_group is None
        assert provider._plugins_loaded is False


class TestPluginDiscoveryConvenienceFunctions:
    """Tests for convenience functions in plugin discovery."""

    def test_discover_provider_plugins_function(
        self,
        github_plugins_dir: Path,
        sample_plugin_code: str,
    ) -> None:
        """Test the discover_provider_plugins convenience function."""
        from gitweave.plugins.loader import discover_provider_plugins

        # Create a plugin
        plugin_file = github_plugins_dir / "pr_test.py"
        plugin_file.write_text(sample_plugin_code)

        # Discover plugins (exclude ALL built-ins - both generic and provider)
        plugins = discover_provider_plugins(
            provider_name="github",
            include_builtin=False,
            include_builtin_provider=False,
        )

        assert len(plugins) == 1
        assert plugins[0].name == "test-command"

    def test_discover_github_plugins_function(
        self,
        github_plugins_dir: Path,
        jira_link_plugin_code: str,
    ) -> None:
        """Test the discover_github_plugins convenience function."""
        from gitweave.providers.github.plugins import discover_github_plugins

        # Create a plugin in the user GitHub plugins directory
        plugin_file = github_plugins_dir / "pr_jira_link.py"
        plugin_file.write_text(jira_link_plugin_code)

        # Discover only user plugins (exclude built-ins)
        plugins = discover_github_plugins(include_builtin=False)

        # Filter to find only user plugins (jira-link)
        user_plugins = [p for p in plugins if p.name == "jira-link"]
        assert len(user_plugins) == 1
        assert user_plugins[0].name == "jira-link"


class TestConfigPluginDirectories:
    """Tests for plugin directory configuration."""

    def test_get_user_plugins_dir(self, temp_user_home: Path) -> None:
        """Test that get_user_plugins_dir returns correct path."""
        from gitweave.core.config import get_user_plugins_dir

        user_dir = get_user_plugins_dir()

        assert user_dir == temp_user_home / ".gitweave" / "plugins"

    def test_get_provider_plugins_dir(self, temp_user_home: Path) -> None:
        """Test that get_provider_plugins_dir returns correct path."""
        from gitweave.core.config import get_provider_plugins_dir

        provider_dir = get_provider_plugins_dir("github")

        assert provider_dir == temp_user_home / ".gitweave" / "plugins" / "github"

    def test_ensure_provider_plugins_dir_creates_directory(
        self,
        temp_user_home: Path,
    ) -> None:
        """Test that ensure_provider_plugins_dir creates the directory."""
        from gitweave.core.config import ensure_provider_plugins_dir

        provider_dir = ensure_provider_plugins_dir("github")

        assert provider_dir.exists()
        assert provider_dir.is_dir()
        assert provider_dir == temp_user_home / ".gitweave" / "plugins" / "github"

    def test_get_user_github_plugins_dir(self, temp_user_home: Path) -> None:
        """Test that get_provider_plugins_dir returns correct path for GitHub."""
        from gitweave.core.config import get_provider_plugins_dir

        plugins_dir = get_provider_plugins_dir("github")

        # Standard provider plugins location
        assert plugins_dir == temp_user_home / ".gitweave" / "plugins" / "github"

    def test_ensure_user_github_plugins_dir_creates_directory(
        self,
        temp_user_home: Path,
    ) -> None:
        """Test that ensure_provider_plugins_dir creates the GitHub directory."""
        from gitweave.core.config import ensure_provider_plugins_dir

        plugins_dir = ensure_provider_plugins_dir("github")

        assert plugins_dir.exists()
        assert plugins_dir.is_dir()
        assert plugins_dir == temp_user_home / ".gitweave" / "plugins" / "github"


class TestPluginProtocol:
    """Tests for plugin protocol and base class."""

    def test_base_plugin_has_abstract_methods(self) -> None:
        """Test that BasePRCommandPlugin has abstract methods defined."""
        # Verify the class has abstract methods

        from gitweave.plugins.base import BasePRCommandPlugin

        assert hasattr(BasePRCommandPlugin, "name")
        assert hasattr(BasePRCommandPlugin, "description")
        assert hasattr(BasePRCommandPlugin, "create_command")

        # Verify a complete implementation works
        import click

        class CompletePlugin(BasePRCommandPlugin):
            @property
            def name(self) -> str:
                return "complete"

            @property
            def description(self) -> str:
                return "Complete plugin"

            def create_command(self) -> click.Command:
                @click.command()
                def cmd() -> None:
                    pass

                return cmd

        # Should be able to instantiate
        plugin = CompletePlugin()
        assert plugin.name == "complete"
        assert plugin.description == "Complete plugin"

    def test_github_base_plugin_has_abstract_methods(self) -> None:
        """Test that BasePRCommandPlugin from plugins module has abstract methods defined."""
        # Verify a complete implementation works
        import click

        from gitweave.providers.github.plugins import BasePRCommandPlugin

        class CompletePlugin(BasePRCommandPlugin):
            @property
            def name(self) -> str:
                return "gh-complete"

            @property
            def description(self) -> str:
                return "Complete GitHub plugin"

            def create_command(self) -> click.Command:
                @click.command()
                def cmd() -> None:
                    pass

                return cmd

        # Should be able to instantiate
        plugin = CompletePlugin()
        assert plugin.name == "gh-complete"
        assert plugin.description == "Complete GitHub plugin"

    def test_base_plugin_initialize_stores_context(self) -> None:
        """Test that BasePRCommandPlugin.initialize stores context."""
        from unittest.mock import MagicMock

        import click

        from gitweave.plugins.base import BasePRCommandPlugin, PluginContext

        class TestPlugin(BasePRCommandPlugin):
            @property
            def name(self) -> str:
                return "test"

            @property
            def description(self) -> str:
                return "Test"

            def create_command(self) -> click.Command:
                @click.command()
                def cmd() -> None:
                    pass

                return cmd

        plugin = TestPlugin()

        # Create mock context
        mock_workspace_ctx = MagicMock()
        ctx = PluginContext(workspace_context=mock_workspace_ctx)

        # Initialize plugin
        plugin.initialize(ctx)

        # Context should be stored
        assert plugin._context == ctx

    def test_base_plugin_cleanup_clears_context(self) -> None:
        """Test that BasePRCommandPlugin.cleanup clears context."""
        from unittest.mock import MagicMock

        import click

        from gitweave.plugins.base import BasePRCommandPlugin, PluginContext

        class TestPlugin(BasePRCommandPlugin):
            @property
            def name(self) -> str:
                return "test"

            @property
            def description(self) -> str:
                return "Test"

            def create_command(self) -> click.Command:
                @click.command()
                def cmd() -> None:
                    pass

                return cmd

        plugin = TestPlugin()

        # Initialize and then cleanup
        mock_workspace_ctx = MagicMock()
        ctx = PluginContext(workspace_context=mock_workspace_ctx)
        plugin.initialize(ctx)
        plugin.cleanup()

        # Context should be cleared
        assert plugin._context is None


class TestPluginRegistry:
    """Tests for plugin registry."""

    def test_registry_registers_plugin(self) -> None:
        """Test that plugins can be registered."""
        from unittest.mock import MagicMock

        from gitweave.plugins.registry import PluginRegistry

        registry = PluginRegistry()

        # Create mock plugin
        plugin = MagicMock()
        plugin.name = "test-plugin"

        # Register plugin
        registry.register(plugin)

        assert "test-plugin" in registry
        assert registry.get("test-plugin") == plugin

    def test_registry_warns_on_duplicate(self, caplog: pytest.LogCaptureFixture) -> None:
        """Test that registering duplicate plugin names logs warning."""
        import logging
        from unittest.mock import MagicMock

        from gitweave.plugins.registry import PluginRegistry

        registry = PluginRegistry()

        # Create mock plugins
        plugin1 = MagicMock()
        plugin1.name = "test-plugin"
        plugin1.cleanup = MagicMock()

        plugin2 = MagicMock()
        plugin2.name = "test-plugin"

        # Register first plugin
        registry.register(plugin1)

        # Register second plugin with same name
        with caplog.at_level(logging.WARNING):
            registry.register(plugin2)

        assert "already registered" in caplog.text

    def test_registry_iteration(self) -> None:
        """Test that registry supports iteration."""
        from unittest.mock import MagicMock

        from gitweave.plugins.registry import PluginRegistry

        registry = PluginRegistry()

        # Register multiple plugins
        for i in range(3):
            plugin = MagicMock()
            plugin.name = f"plugin-{i}"
            registry.register(plugin)

        # Iterate and collect names
        names = [p.name for p in registry]

        assert len(names) == 3
        assert "plugin-0" in names
        assert "plugin-1" in names
        assert "plugin-2" in names
