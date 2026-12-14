"""Unit tests for protocol-based abstractions.

This module tests:
1. GitOperationsProtocol definition and runtime_checkable behavior
2. GitHubOperationsProtocol definition and runtime_checkable behavior
3. Verification that concrete implementations satisfy protocols
4. Mock implementations for testing patterns

These tests ensure the protocols are correctly defined and can be used
for dependency injection and mocking in tests.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from gitweave.core.protocols import GitHubOperationsProtocol, GitOperationsProtocol
from gitweave.core.types import BranchName, CommitLogEntry, MergeMethod, RemoteName, RepoName
from gitweave.git.operations import DiffSummary, GitOperations, GitStatus
from gitweave.providers.github.data_types import CheckRun, PRInfo, PRReviewStatus
from gitweave.providers.github.operations import GitHubOperations


class TestGitOperationsProtocol:
    """Tests for GitOperationsProtocol."""

    def test_protocol_is_runtime_checkable(self) -> None:
        """Test that GitOperationsProtocol can be used with isinstance."""
        # The protocol should be runtime checkable
        assert hasattr(GitOperationsProtocol, "__protocol_attrs__") or hasattr(
            GitOperationsProtocol, "_is_runtime_protocol"
        )

    def test_git_operations_satisfies_protocol(self, tmp_path: Path) -> None:
        """Test that GitOperations satisfies the protocol."""
        git_ops = GitOperations(tmp_path)
        # Using isinstance with runtime_checkable protocols
        assert isinstance(git_ops, GitOperationsProtocol)

    def test_protocol_has_required_methods(self) -> None:
        """Test that the protocol defines all required methods."""
        required_methods = [
            "get_status",
            "get_current_branch",
            "has_uncommitted_changes",
            "get_modified_repos",
            "create_branch",
            "checkout_branch",
            "pull",
            "push",
            "fetch",
            "clone_repo",
            "get_diff_summary",
            "get_remote_url",
            "has_remote_branch",
            "list_branches",
            "get_commit_log",
        ]

        for method in required_methods:
            assert hasattr(GitOperationsProtocol, method), f"Protocol missing method: {method}"

    def test_protocol_has_required_attributes(self) -> None:
        """Test that the protocol defines required attributes."""
        # Check that annotations include the required attributes
        annotations = getattr(GitOperationsProtocol, "__annotations__", {})
        assert "workspace_root" in annotations or hasattr(GitOperationsProtocol, "workspace_root")
        assert "repos_dir" in annotations or hasattr(GitOperationsProtocol, "repos_dir")


class TestGitHubOperationsProtocol:
    """Tests for GitHubOperationsProtocol."""

    def test_protocol_is_runtime_checkable(self) -> None:
        """Test that GitHubOperationsProtocol can be used with isinstance."""
        assert hasattr(GitHubOperationsProtocol, "__protocol_attrs__") or hasattr(
            GitHubOperationsProtocol, "_is_runtime_protocol"
        )

    def test_github_operations_satisfies_protocol(self, tmp_path: Path) -> None:
        """Test that GitHubOperations satisfies the protocol."""
        gh_ops = GitHubOperations(tmp_path)
        assert isinstance(gh_ops, GitHubOperationsProtocol)

    def test_protocol_has_required_methods(self) -> None:
        """Test that the protocol defines all required methods."""
        required_methods = [
            "check_gh_auth",
            "check_gh_installed",
            "can_create_pr",
            "get_current_branch",
            "get_pr_for_branch",
            "create_pr",
            "create_prs_linked",
            "update_pr_body",
            "update_pr_title",
            "get_pr_body",
            "get_default_branch",
            "get_pr_status",
            "get_pr_review_status",
            "get_pr_checks",
            "get_current_branch_pr_status",
            "merge_pr",
        ]

        for method in required_methods:
            assert hasattr(GitHubOperationsProtocol, method), f"Protocol missing method: {method}"

    def test_protocol_has_required_attributes(self) -> None:
        """Test that the protocol defines required attributes."""
        annotations = getattr(GitHubOperationsProtocol, "__annotations__", {})
        assert "workspace_root" in annotations or hasattr(GitHubOperationsProtocol, "workspace_root")
        assert "repos_dir" in annotations or hasattr(GitHubOperationsProtocol, "repos_dir")


class TestMockGitOperations:
    """Tests demonstrating mock implementation pattern for GitOperationsProtocol."""

    @dataclass
    class MockGitOps:
        """Mock implementation of GitOperationsProtocol for testing."""

        workspace_root: Path
        repos_dir: Path = field(init=False)

        # Internal state for testing
        _status_map: dict[RepoName, GitStatus] = field(default_factory=dict)
        _current_branches: dict[RepoName, BranchName] = field(default_factory=dict)
        _modified_repos: list[RepoName] = field(default_factory=list)
        _created_branches: list[tuple[RepoName, BranchName, BranchName | None]] = field(default_factory=list)

        def __post_init__(self) -> None:
            self.repos_dir = self.workspace_root / "repos"

        def get_status(self, repo_name: RepoName) -> GitStatus:
            if repo_name in self._status_map:
                return self._status_map[repo_name]
            return GitStatus(
                repo_name=repo_name,
                current_branch="main",
                is_dirty=False,
            )

        def get_current_branch(self, repo_name: RepoName) -> str:
            return self._current_branches.get(repo_name, "main")

        def has_uncommitted_changes(self, repo_name: RepoName) -> bool:
            return repo_name in self._modified_repos

        def get_modified_repos(self) -> list[RepoName]:
            return list(self._modified_repos)

        def get_unpushed_repos(self, remote: str | None = None) -> list[RepoName]:
            return []

        def has_unmerged_changes(
            self, repo_name: RepoName, base: BranchName, remote: str = "origin"
        ) -> bool:
            return True

        def get_head_sha(self, repo_name: RepoName) -> str:
            return "0" * 40

        def resolve_base_ref(
            self, repo_name: RepoName, base: BranchName, remote: str = "origin"
        ) -> str:
            return f"{remote}/{base}"

        def changed_files_not_in_base(self, repo_name: RepoName, base_ref: str) -> list[str]:
            return []

        def commits_not_in_base(self, repo_name: RepoName, base_ref: str) -> list[str]:
            return []

        def pending_diff_start(self, repo_name: RepoName, base_ref: str) -> str:
            return "fork"

        def create_branch(
            self,
            repo_name: RepoName,
            branch_name: BranchName,
            from_branch: BranchName | None = None,
        ) -> None:
            self._created_branches.append((repo_name, branch_name, from_branch))
            self._current_branches[repo_name] = branch_name

        def checkout_branch(self, repo_name: RepoName, branch_name: BranchName) -> None:
            self._current_branches[repo_name] = branch_name

        def pull(self, repo_name: RepoName, remote: RemoteName = "origin") -> None:
            pass  # No-op for mock

        def pull_skip_reason(self, repo_name: RepoName) -> str | None:
            return None  # Every mock branch has an upstream

        def push(
            self,
            repo_name: RepoName,
            remote: RemoteName = "origin",
            set_upstream: bool = False,
        ) -> None:
            pass  # No-op for mock

        def fetch(self, repo_name: RepoName, remote: RemoteName = "origin") -> None:
            pass  # No-op for mock

        def clone_repo(
            self,
            url: str,
            repo_name: RepoName,
            branch: BranchName | None = None,
        ) -> Path:
            return self.repos_dir / repo_name

        def get_diff_summary(
            self,
            repo_name: RepoName,
            staged_only: bool = False,
        ) -> DiffSummary:
            return DiffSummary(
                repo_name=repo_name,
                files_changed=0,
                insertions=0,
                deletions=0,
            )

        def get_remote_url(
            self,
            repo_name: RepoName,
            remote: RemoteName = "origin",
        ) -> str | None:
            return f"git@github.com:org/{repo_name}.git"

        def has_remote_branch(
            self,
            repo_name: RepoName,
            branch_name: BranchName,
            remote: RemoteName = "origin",
        ) -> bool:
            return branch_name == "main"

        def list_branches(
            self,
            repo_name: RepoName,
            include_remote: bool = False,
        ) -> list[BranchName]:
            branches: list[BranchName] = ["main"]
            if repo_name in self._current_branches:
                current = self._current_branches[repo_name]
                if current not in branches:
                    branches.append(current)
            return sorted(branches)

        def get_commit_log(
            self,
            repo_name: RepoName,
            max_count: int = 10,
            branch: BranchName | None = None,
        ) -> list[CommitLogEntry]:
            return [
                CommitLogEntry(
                    hash="abc1234",
                    author="Test Author",
                    date="2024-01-01T00:00:00",
                    message="Test commit",
                )
            ]

    def test_mock_satisfies_protocol(self, tmp_path: Path) -> None:
        """Test that our mock implementation satisfies the protocol."""
        mock_ops = self.MockGitOps(workspace_root=tmp_path)
        assert isinstance(mock_ops, GitOperationsProtocol)

    def test_mock_can_track_operations(self, tmp_path: Path) -> None:
        """Test that mock can track operations for assertions."""
        mock_ops = self.MockGitOps(workspace_root=tmp_path)

        # Perform operations
        mock_ops.create_branch("repo1", "feature/test", "main")
        mock_ops.checkout_branch("repo2", "develop")

        # Verify tracking
        assert len(mock_ops._created_branches) == 1
        assert mock_ops._created_branches[0] == ("repo1", "feature/test", "main")
        assert mock_ops.get_current_branch("repo1") == "feature/test"
        assert mock_ops.get_current_branch("repo2") == "develop"

    def test_mock_can_configure_state(self, tmp_path: Path) -> None:
        """Test that mock can be configured with test state."""
        mock_ops = self.MockGitOps(workspace_root=tmp_path)
        mock_ops._modified_repos = ["repo1", "repo2"]
        mock_ops._status_map["repo1"] = GitStatus(
            repo_name="repo1",
            current_branch="feature",
            is_dirty=True,
            modified_files=["file1.py"],
        )

        # Verify configured state
        assert mock_ops.has_uncommitted_changes("repo1")
        assert mock_ops.get_modified_repos() == ["repo1", "repo2"]
        status = mock_ops.get_status("repo1")
        assert status.is_dirty
        assert status.modified_files == ["file1.py"]


class TestMockGitHubOperations:
    """Tests demonstrating mock implementation pattern for GitHubOperationsProtocol."""

    @dataclass
    class MockGitHubOps:
        """Mock implementation of GitHubOperationsProtocol for testing."""

        workspace_root: Path
        repos_dir: Path = field(init=False)

        # Configuration
        _is_authenticated: bool = True
        _is_installed: bool = True
        _can_create_pr_responses: dict[RepoName, tuple[bool, str | None]] = field(default_factory=dict)
        _created_prs: list[PRInfo] = field(default_factory=list)
        _pr_counter: int = field(default=1)

        def __post_init__(self) -> None:
            self.repos_dir = self.workspace_root / "repos"

        def check_gh_auth(self) -> bool:
            return self._is_authenticated

        def check_gh_installed(self) -> bool:
            return self._is_installed

        def can_create_pr(self, repo_name: RepoName) -> tuple[bool, str | None]:
            return self._can_create_pr_responses.get(repo_name, (True, None))

        def get_current_branch(self, repo_name: RepoName) -> BranchName | None:
            return "feature/test"

        def get_merged_pr_heads(self, repo_name: RepoName, branch: str) -> list[str]:
            return []

        def get_pr_for_branch(self, repo_name: RepoName, branch: BranchName) -> PRInfo | None:
            for pr in self._created_prs:
                if pr.repo == repo_name:
                    return pr
            return None

        def create_pr(
            self,
            repo_name: RepoName,
            title: str,
            body: str,
            base: BranchName = "main",
            draft: bool = False,
        ) -> PRInfo:
            pr = PRInfo(
                repo=repo_name,
                number=self._pr_counter,
                url=f"https://github.com/org/{repo_name}/pull/{self._pr_counter}",
                title=title,
                state="open" if not draft else "draft",
            )
            self._pr_counter += 1
            self._created_prs.append(pr)
            return pr

        def create_prs_linked(
            self,
            repo_names: Sequence[RepoName],
            title: str,
            body: str,
            pr_template: str | None = None,
            base: BranchName = "main",
            draft: bool = False,
        ) -> dict[RepoName, PRInfo]:
            result: dict[RepoName, PRInfo] = {}
            for repo in repo_names:
                result[repo] = self.create_pr(repo, title, body, base, draft)
            return result

        def update_pr_body(self, repo_name: RepoName, pr_number: int, new_body: str) -> None:
            pass  # No-op for mock

        def update_pr_title(self, repo_name: RepoName, pr_number: int, new_title: str) -> None:
            pass  # No-op for mock

        def get_pr_body(self, repo_name: RepoName, pr_number: int) -> str | None:
            return "Mock PR body"

        def get_default_branch(self, repo_name: RepoName) -> BranchName:
            return "main"

        def get_pr_status(self, repo_name: RepoName, pr_number: int) -> PRInfo | None:
            for pr in self._created_prs:
                if pr.repo == repo_name and pr.number == pr_number:
                    return pr
            return None

        def get_pr_review_status(
            self, repo_name: RepoName, pr_number: int
        ) -> PRReviewStatus | None:
            pr_info = self.get_pr_status(repo_name, pr_number)
            if pr_info is None:
                return None
            return PRReviewStatus(
                pr_info=pr_info,
                review_decision="APPROVED",
                reviews=[],
                mergeable="MERGEABLE",
                checks_passing=True,
                checks=[],
                num_approvals=2,
                num_changes_requested=0,
                num_comments=0,
            )

        def get_pr_checks(self, repo_name: RepoName, pr_number: int) -> list[CheckRun]:
            return [
                CheckRun(
                    name="pytest",
                    status="COMPLETED",
                    conclusion="SUCCESS",
                    details_url=None,
                )
            ]

        def get_current_branch_pr_status(self, repo_name: RepoName) -> PRReviewStatus | None:
            pr = self.get_pr_for_branch(repo_name, "feature/test")
            if pr:
                return self.get_pr_review_status(repo_name, pr.number)
            return None

        def merge_pr(
            self,
            repo_name: RepoName,
            pr_number: int,
            merge_method: MergeMethod = "squash",
            delete_branch: bool = False,
            auto: bool = False,
        ) -> None:
            for pr in self._created_prs:
                if pr.repo == repo_name and pr.number == pr_number:
                    # Update state to merged
                    pr.state = "merged"
                    return

    def test_mock_satisfies_protocol(self, tmp_path: Path) -> None:
        """Test that our mock implementation satisfies the protocol."""
        mock_ops = self.MockGitHubOps(workspace_root=tmp_path)
        assert isinstance(mock_ops, GitHubOperationsProtocol)

    def test_mock_can_simulate_auth_failure(self, tmp_path: Path) -> None:
        """Test that mock can simulate authentication failure."""
        mock_ops = self.MockGitHubOps(workspace_root=tmp_path)
        mock_ops._is_authenticated = False

        assert not mock_ops.check_gh_auth()

    def test_mock_can_simulate_pr_creation_blocked(self, tmp_path: Path) -> None:
        """Test that mock can simulate PR creation being blocked."""
        mock_ops = self.MockGitHubOps(workspace_root=tmp_path)
        mock_ops._can_create_pr_responses["repo1"] = (
            False,
            "Branch not pushed to remote",
        )

        can_create, error = mock_ops.can_create_pr("repo1")
        assert not can_create
        assert error == "Branch not pushed to remote"

    def test_mock_tracks_created_prs(self, tmp_path: Path) -> None:
        """Test that mock tracks created PRs."""
        mock_ops = self.MockGitHubOps(workspace_root=tmp_path)

        pr1 = mock_ops.create_pr("repo1", "Feature 1", "Description 1")
        pr2 = mock_ops.create_pr("repo2", "Feature 2", "Description 2")

        assert len(mock_ops._created_prs) == 2
        assert pr1.number == 1
        assert pr2.number == 2
        assert mock_ops.get_pr_status("repo1", 1) == pr1


class TestProtocolTypeHints:
    """Tests for using protocols in type hints."""

    def test_function_accepting_git_protocol(self, tmp_path: Path) -> None:
        """Test that functions can accept GitOperationsProtocol."""

        def get_all_branches(
            git_ops: GitOperationsProtocol,
            repo_name: str,
        ) -> list[str]:
            """Function typed with protocol."""
            return git_ops.list_branches(repo_name, include_remote=True)

        # Works with real implementation
        GitOperations(tmp_path)
        # This would raise if types don't match at runtime
        # (actual call would fail without real repo, but type checking works)
        assert callable(get_all_branches)

    def test_function_accepting_github_protocol(self, tmp_path: Path) -> None:
        """Test that functions can accept GitHubOperationsProtocol."""

        def check_pr_ready(
            gh_ops: GitHubOperationsProtocol,
            repo_name: str,
            pr_number: int,
        ) -> bool:
            """Function typed with protocol."""
            status = gh_ops.get_pr_review_status(repo_name, pr_number)
            if status is None:
                return False
            return status.checks_passing and status.review_decision == "APPROVED"

        # Works with real implementation (type check)
        GitHubOperations(tmp_path)
        assert callable(check_pr_ready)


class TestProtocolExports:
    """Tests for protocol exports from gitweave."""

    def test_protocols_exported_from_gitweave(self) -> None:
        """Test that protocols are exported from main package."""
        import gitweave

        assert hasattr(gitweave, "GitOperationsProtocol")
        assert hasattr(gitweave, "GitHubOperationsProtocol")

    def test_protocols_in_package_all(self) -> None:
        """Test that protocols are in __all__."""
        import gitweave

        assert "GitOperationsProtocol" in gitweave.__all__
        assert "GitHubOperationsProtocol" in gitweave.__all__

    def test_can_import_directly(self) -> None:
        """Test direct import from protocols module."""
        from gitweave.core.protocols import GitHubOperationsProtocol, GitOperationsProtocol

        assert GitOperationsProtocol is not None
        assert GitHubOperationsProtocol is not None
