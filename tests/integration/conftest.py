"""Shared fixtures for integration tests.

This module provides fixtures for creating isolated test workspaces
with mock git repositories for end-to-end workflow testing.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from click.testing import CliRunner

from git import Repo

if TYPE_CHECKING:
    from collections.abc import Generator


# =============================================================================
# Constants
# =============================================================================

REGISTRY_TEMPLATE = """\
version: "1.0"
repos:
{repo_definitions}

suggestion_rules:
  - keywords: [model, inference]
    repos: [repo-a, repo-b]

pr_template: |
  ## Summary
  {{description}}

  ## Related PRs
  {{related_prs}}
"""

REPO_TEMPLATE = """\
  {name}:
    url: {url}
    depends_on: [{depends_on}]
    type: library
    primary: {primary}
"""


# =============================================================================
# Mock Repository Builder
# =============================================================================


class MockRepoBuilder:
    """Builder for creating mock git repositories for testing.

    This class provides a fluent interface for creating git repositories
    with specific configurations, commits, branches, and files.

    Example:
        >>> builder = MockRepoBuilder(tmp_path / "repos" / "my-repo")
        >>> builder.init().add_file("README.md", "# My Repo").commit("Initial commit")
        >>> builder.create_branch("feature/test").add_file("test.py", "# test")
        >>> builder.commit("Add test file")
    """

    def __init__(self, repo_path: Path) -> None:
        """Initialize the mock repo builder.

        Args:
            repo_path: Path where the repository will be created.
        """
        self.repo_path = repo_path
        self._repo: Repo | None = None
        self._default_branch: str = "main"

    @property
    def repo(self) -> Repo:
        """Get the GitPython Repo object."""
        if self._repo is None:
            raise RuntimeError("Repository not initialized. Call init() first.")
        return self._repo

    def init(self, bare: bool = False) -> MockRepoBuilder:
        """Initialize a new git repository.

        Args:
            bare: If True, create a bare repository.

        Returns:
            Self for method chaining.
        """
        self.repo_path.mkdir(parents=True, exist_ok=True)
        self._repo = Repo.init(self.repo_path, bare=bare, initial_branch="main")

        # Configure user for commits
        with self._repo.config_writer() as config:
            config.set_value("user", "name", "Test User")
            config.set_value("user", "email", "test@example.com")

        return self

    def add_file(
        self,
        path: str,
        content: str,
        stage: bool = True,
    ) -> MockRepoBuilder:
        """Add a file to the repository.

        Args:
            path: Relative path for the file.
            content: File content.
            stage: If True, stage the file for commit.

        Returns:
            Self for method chaining.
        """
        file_path = self.repo_path / path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content)

        if stage:
            self.repo.index.add([path])

        return self

    def modify_file(
        self,
        path: str,
        content: str,
        stage: bool = True,
    ) -> MockRepoBuilder:
        """Modify an existing file.

        Args:
            path: Relative path for the file.
            content: New file content.
            stage: If True, stage the modification.

        Returns:
            Self for method chaining.
        """
        return self.add_file(path, content, stage)

    def delete_file(self, path: str, stage: bool = True) -> MockRepoBuilder:
        """Delete a file from the repository.

        Args:
            path: Relative path for the file.
            stage: If True, stage the deletion.

        Returns:
            Self for method chaining.
        """
        file_path = self.repo_path / path
        if file_path.exists():
            file_path.unlink()
            if stage:
                self.repo.index.remove([path])

        return self

    def commit(self, message: str) -> MockRepoBuilder:
        """Create a commit with staged changes.

        Args:
            message: Commit message.

        Returns:
            Self for method chaining.
        """
        self.repo.index.commit(message)
        return self

    def create_branch(
        self,
        branch_name: str,
        checkout: bool = True,
    ) -> MockRepoBuilder:
        """Create a new branch.

        Args:
            branch_name: Name of the new branch.
            checkout: If True, checkout the new branch.

        Returns:
            Self for method chaining.
        """
        new_branch = self.repo.create_head(branch_name)
        if checkout:
            new_branch.checkout()
        return self

    def checkout(self, branch_name: str) -> MockRepoBuilder:
        """Checkout an existing branch.

        Args:
            branch_name: Name of the branch to checkout.

        Returns:
            Self for method chaining.
        """
        self.repo.heads[branch_name].checkout()
        return self

    def add_remote(
        self,
        name: str = "origin",
        url: str | None = None,
    ) -> MockRepoBuilder:
        """Add a remote to the repository.

        Args:
            name: Remote name (default: origin).
            url: Remote URL. If None, uses a fake URL based on repo name.

        Returns:
            Self for method chaining.
        """
        if url is None:
            url = f"git@github.com:test-org/{self.repo_path.name}.git"
        self.repo.create_remote(name, url)
        return self

    def create_tracking_branch(
        self,
        local_branch: str,
        remote: str = "origin",
    ) -> MockRepoBuilder:
        """Set up a local branch to track a remote branch.

        Note: This requires a bare remote repo to push to.

        Args:
            local_branch: Name of the local branch.
            remote: Remote name.

        Returns:
            Self for method chaining.
        """
        # For testing, we'll simulate tracking by just setting config
        with self.repo.config_writer() as config:
            config.set_value(
                f'branch "{local_branch}"',
                "remote",
                remote,
            )
            config.set_value(
                f'branch "{local_branch}"',
                "merge",
                f"refs/heads/{local_branch}",
            )
        return self

    def get_current_branch(self) -> str:
        """Get the name of the current branch.

        Returns:
            Current branch name.
        """
        return self.repo.active_branch.name


@dataclass
class WorkspaceFixture:
    """Container for workspace test fixture data.

    Holds the workspace path and the builder for accessing repo builders.

    Attributes:
        path: Path to the workspace root directory.
        builder: MockWorkspaceBuilder used to create the workspace.
    """

    path: Path
    builder: MockWorkspaceBuilder

    def __fspath__(self) -> str:
        """Support os.fspath() for Path-like behavior."""
        return str(self.path)

    @property
    def parent(self) -> Path:
        """Get parent directory of the workspace."""
        return self.path.parent

    def __truediv__(self, other: str) -> Path:
        """Support / operator for path joining."""
        return self.path / other


class MockWorkspaceBuilder:
    """Builder for creating complete mock workspaces for testing.

    Creates a workspace directory structure with registry.yaml and
    multiple mock git repositories.

    Example:
        >>> builder = MockWorkspaceBuilder(tmp_path)
        >>> workspace = (
        ...     builder
        ...     .add_repo("repo-a", depends_on=[], primary=True)
        ...     .add_repo("repo-b", depends_on=["repo-a"])
        ...     .build()
        ... )
    """

    def __init__(self, base_path: Path) -> None:
        """Initialize the workspace builder.

        Args:
            base_path: Base path for the workspace.
        """
        self.base_path = base_path
        self._repos: dict[str, dict[str, Any]] = {}
        self._repo_builders: dict[str, MockRepoBuilder] = {}

    def add_repo(
        self,
        name: str,
        depends_on: list[str] | None = None,
        primary: bool = False,
        url: str | None = None,
        with_initial_commit: bool = True,
        with_remote: bool = True,
    ) -> MockWorkspaceBuilder:
        """Add a repository to the workspace.

        Args:
            name: Repository name.
            depends_on: List of dependency repository names.
            primary: If True, mark as primary repository.
            url: Custom URL. If None, generates a fake URL.
            with_initial_commit: If True, create initial commit.
            with_remote: If True, add origin remote.

        Returns:
            Self for method chaining.
        """
        depends_on = depends_on or []
        if url is None:
            url = f"git@github.com:test-org/{name}.git"

        self._repos[name] = {
            "name": name,
            "url": url,
            "depends_on": depends_on,
            "primary": primary,
            "with_initial_commit": with_initial_commit,
            "with_remote": with_remote,
        }
        return self

    def build(self) -> Path:
        """Build the workspace with all configured repositories.

        Returns:
            Path to the workspace root.
        """
        workspace_root = self.base_path
        workspace_root.mkdir(parents=True, exist_ok=True)

        # Create .workspace directory with registry.yaml
        workspace_dir = workspace_root / ".workspace"
        workspace_dir.mkdir(exist_ok=True)

        # Build repository definitions for registry.yaml
        repo_definitions_parts = []
        for name, config in self._repos.items():
            depends_str = ", ".join(config["depends_on"])
            primary_str = "true" if config["primary"] else "false"
            repo_def = REPO_TEMPLATE.format(
                name=name,
                url=config["url"],
                depends_on=depends_str,
                primary=primary_str,
            )
            repo_definitions_parts.append(repo_def)

        registry_content = REGISTRY_TEMPLATE.format(
            repo_definitions="\n".join(repo_definitions_parts)
        )
        (workspace_dir / "registry.yaml").write_text(registry_content)

        # Create repos directory
        repos_dir = workspace_root / "repos"
        repos_dir.mkdir(exist_ok=True)

        # Create each repository
        for name, config in self._repos.items():
            repo_path = repos_dir / name
            builder = MockRepoBuilder(repo_path)
            builder.init()

            if config["with_initial_commit"]:
                builder.add_file("README.md", f"# {name}\n\nTest repository.")
                builder.commit("Initial commit")

            if config["with_remote"]:
                builder.add_remote("origin", config["url"])

            self._repo_builders[name] = builder

        return workspace_root

    def get_repo_builder(self, name: str) -> MockRepoBuilder:
        """Get the repo builder for a specific repository.

        Args:
            name: Repository name.

        Returns:
            MockRepoBuilder for the repository.

        Raises:
            KeyError: If repository not found.
        """
        if name not in self._repo_builders:
            raise KeyError(f"Repository '{name}' not found in workspace")
        return self._repo_builders[name]


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def integration_cli_runner() -> CliRunner:
    """Create a CLI runner for integration tests.

    Returns:
        CliRunner configured for integration testing.
    """
    return CliRunner()


@pytest.fixture
def mock_workspace_builder(tmp_path: Path) -> MockWorkspaceBuilder:
    """Create a MockWorkspaceBuilder instance.

    Args:
        tmp_path: Pytest temporary path fixture.

    Returns:
        MockWorkspaceBuilder for creating test workspaces.
    """
    return MockWorkspaceBuilder(tmp_path)


@pytest.fixture
def simple_workspace(tmp_path: Path) -> Generator[WorkspaceFixture, None, None]:
    """Create a simple workspace with two repositories.

    Creates a workspace with repo-a (primary, no dependencies) and
    repo-b (depends on repo-a).

    Args:
        tmp_path: Pytest temporary path fixture.

    Yields:
        WorkspaceFixture with path and builder access.
    """
    builder = MockWorkspaceBuilder(tmp_path)
    workspace_path = (
        builder.add_repo("repo-a", depends_on=[], primary=True)
        .add_repo("repo-b", depends_on=["repo-a"])
        .build()
    )

    yield WorkspaceFixture(path=workspace_path, builder=builder)

    # Cleanup is handled by tmp_path fixture


@pytest.fixture
def workspace_with_changes(
    simple_workspace: WorkspaceFixture,
) -> Generator[WorkspaceFixture, None, None]:
    """Create a workspace with uncommitted changes.

    Creates the simple workspace and then adds uncommitted changes
    to one of the repositories.

    Args:
        simple_workspace: Simple workspace fixture.

    Yields:
        WorkspaceFixture with changes.
    """
    # Add uncommitted changes to repo-a
    repo_a = simple_workspace.builder.get_repo_builder("repo-a")
    repo_a.add_file("new_file.py", "# New file content\nprint('hello')")
    repo_a.add_file("another.py", "# Another file", stage=False)

    yield simple_workspace


@pytest.fixture
def workspace_with_feature_branch(
    simple_workspace: WorkspaceFixture,
) -> Generator[WorkspaceFixture, None, None]:
    """Create a workspace with a feature branch in all repos.

    Creates the simple workspace and then creates a feature branch
    in each repository with some changes.

    Args:
        simple_workspace: Simple workspace fixture.

    Yields:
        WorkspaceFixture with feature branches.
    """
    for name in ["repo-a", "repo-b"]:
        repo = simple_workspace.builder.get_repo_builder(name)
        repo.create_branch("feature/test-branch")
        repo.add_file(f"{name}_feature.py", f"# Feature code for {name}")
        repo.commit(f"Add feature to {name}")

    yield simple_workspace


@pytest.fixture
def workspace_with_remote_repos(tmp_path: Path) -> Generator[dict[str, Any], None, None]:
    """Create a workspace with actual remote (bare) repositories.

    This fixture creates both a workspace and corresponding bare
    repositories that can be used as remotes for testing push/pull.

    Args:
        tmp_path: Pytest temporary path fixture.

    Yields:
        Dictionary with 'workspace', 'remotes', and 'builder' keys.
    """
    workspace_dir = tmp_path / "workspace"
    remotes_dir = tmp_path / "remotes"
    remotes_dir.mkdir()

    # Create bare repositories first with initial_branch set
    bare_repos: dict[str, Path] = {}
    for name in ["repo-a", "repo-b"]:
        bare_path = remotes_dir / f"{name}.git"
        Repo.init(bare_path, bare=True)
        bare_repos[name] = bare_path

    # Create workspace with repos pointing to bare repos
    builder = MockWorkspaceBuilder(workspace_dir)
    builder.add_repo(
        "repo-a",
        depends_on=[],
        primary=True,
        url=str(bare_repos["repo-a"]),
    )
    builder.add_repo(
        "repo-b",
        depends_on=["repo-a"],
        url=str(bare_repos["repo-b"]),
    )
    workspace_path = builder.build()

    # Push initial commits to bare repos using the actual branch name
    for name in ["repo-a", "repo-b"]:
        repo_builder = builder.get_repo_builder(name)
        repo = repo_builder.repo
        # Get the actual branch name
        branch_name = repo.active_branch.name
        # Push to bare repo
        repo.remotes.origin.push(refspec=f"{branch_name}:{branch_name}")
        # Set up tracking - need to fetch first to get remote refs
        repo.remotes.origin.fetch()
        if branch_name in [ref.remote_head for ref in repo.remotes.origin.refs]:
            repo.heads[branch_name].set_tracking_branch(
                repo.remotes.origin.refs[branch_name]
            )

    yield {
        "workspace": WorkspaceFixture(path=workspace_path, builder=builder),
        "remotes": remotes_dir,
        "builder": builder,
    }


@pytest.fixture
def multi_repo_workspace(tmp_path: Path) -> Generator[WorkspaceFixture, None, None]:
    """Create a workspace with multiple repositories and dependencies.

    Creates a more complex workspace:
    - core (no dependencies, primary)
    - lib-a (depends on core)
    - lib-b (depends on core)
    - app (depends on lib-a, lib-b)

    Args:
        tmp_path: Pytest temporary path fixture.

    Yields:
        WorkspaceFixture with complex dependency structure.
    """
    builder = MockWorkspaceBuilder(tmp_path)
    workspace_path = (
        builder.add_repo("core", depends_on=[], primary=True)
        .add_repo("lib-a", depends_on=["core"])
        .add_repo("lib-b", depends_on=["core"])
        .add_repo("app", depends_on=["lib-a", "lib-b"])
        .build()
    )

    yield WorkspaceFixture(path=workspace_path, builder=builder)
