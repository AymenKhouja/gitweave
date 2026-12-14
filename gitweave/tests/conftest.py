"""Shared test fixtures for GitWeave tests."""

from __future__ import annotations

import sys
from collections.abc import Generator
from pathlib import Path

import pytest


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
