"""Pytest configuration and shared fixtures for gitweave tests.

This module provides common fixtures and configuration for the test suite,
enabling consistent test setup across all test modules.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from click.testing import CliRunner

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path


@pytest.fixture
def cli_runner() -> CliRunner:
    """Create a Click CLI test runner.

    Returns:
        A CliRunner instance for testing CLI commands.
    """
    return CliRunner()


@pytest.fixture
def isolated_cli_runner() -> Generator[CliRunner, None, None]:
    """Create an isolated Click CLI test runner with a temporary directory.

    This runner creates a temporary directory and changes to it before
    running commands, providing isolation for file-system operations.

    Yields:
        A CliRunner instance with isolated filesystem.
    """
    runner = CliRunner()
    with runner.isolated_filesystem():
        yield runner


@pytest.fixture
def temp_workspace(tmp_path: Path) -> Path:
    """Create a temporary workspace directory for testing.

    Args:
        tmp_path: Pytest's built-in temporary path fixture.

    Returns:
        Path to a temporary workspace directory.
    """
    workspace = tmp_path / "test-workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    return workspace


@pytest.fixture
def mock_git_repo(temp_workspace: Path) -> Path:
    """Create a mock git repository for testing.

    Args:
        temp_workspace: Temporary workspace directory.

    Returns:
        Path to the mock git repository.
    """
    git_dir = temp_workspace / ".git"
    git_dir.mkdir(parents=True, exist_ok=True)

    # Create minimal git config
    config_file = git_dir / "config"
    config_file.write_text(
        "[core]\n\trepositoryformatversion = 0\n\tfilemode = true\n\tbare = false\n"
    )

    # Create HEAD reference
    head_file = git_dir / "HEAD"
    head_file.write_text("ref: refs/heads/main\n")

    return temp_workspace


@pytest.fixture
def fixture_wiki(tmp_path: Path) -> Path:
    """A copy of the small prebuilt quire wiki in tests/fixtures/wiki.

    Two repos (api, web), three concept pages, one page without frontmatter,
    and a SIMILAR edge between upload-handling (api) and image-upload (web).
    """
    import shutil
    from pathlib import Path as _Path

    source = _Path(__file__).parent / "fixtures" / "wiki"
    target = tmp_path / "wiki"
    shutil.copytree(source, target)
    return target
