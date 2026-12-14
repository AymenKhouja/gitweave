"""Protocol-based abstractions for Git and GitHub operations.

This module defines Protocol classes that specify the interfaces for
Git and GitHub operations. These protocols enable:

1. Better testability through easier mocking
2. Clear API contracts for implementations
3. Support for alternative implementations (e.g., GitLab support)
4. Structural subtyping (duck typing) with static type checking

Example:
    >>> from gitweave.core.protocols import GitOperationsProtocol
    >>> def sync_repo(git_ops: GitOperationsProtocol, repo_name: str) -> None:
    ...     '''Sync a repository using any git operations implementation.'''
    ...     git_ops.fetch(repo_name)
    ...     git_ops.pull(repo_name)

    >>> # Works with the real implementation
    >>> from gitweave.git_ops import GitOperations
    >>> git_ops = GitOperations(Path("/workspace"))
    >>> sync_repo(git_ops, "my-repo")

    >>> # Also works with mock implementations for testing
    >>> class MockGitOps:
    ...     def fetch(self, repo_name: str, remote: str = "origin") -> None:
    ...         pass
    ...     def pull(self, repo_name: str, remote: str = "origin") -> None:
    ...         pass
    ...     # ... other methods
    >>> mock_ops = MockGitOps()
    >>> isinstance(mock_ops, GitOperationsProtocol)  # True with runtime_checkable
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from gitweave.core.types import (
    BranchName,
    CommitLogEntry,
    MergeMethod,
    RemoteName,
    RepoName,
)

if TYPE_CHECKING:
    from gitweave.git.operations import DiffSummary, GitStatus
    from gitweave.providers.github import CheckRun, PRInfo, PRReviewStatus


@runtime_checkable
class GitOperationsProtocol(Protocol):
    """Protocol defining the interface for Git operations.

    This protocol specifies the methods that any Git operations implementation
    must provide. The concrete implementation is `GitOperations` in `git_ops.py`.

    Implementations should handle:
    - Repository status checking
    - Branch management (create, checkout, list)
    - Remote operations (fetch, pull, push, clone)
    - Diff and commit log retrieval

    Attributes:
        workspace_root: Root directory of the workspace.
        repos_dir: Directory containing all repositories.

    Example:
        >>> # Type hint a function to accept any git operations implementation
        >>> def get_repo_status(
        ...     git_ops: GitOperationsProtocol,
        ...     repo_name: str
        ... ) -> GitStatus:
        ...     return git_ops.get_status(repo_name)
    """

    workspace_root: Path
    repos_dir: Path

    def get_status(self, repo_name: RepoName) -> GitStatus:
        """Get status for a repository.

        Args:
            repo_name: Name of the repository.

        Returns:
            GitStatus object with all status information including
            current branch, dirty state, modified files, etc.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
            GitError: If the path is not a valid git repository.
        """
        ...

    def get_current_branch(self, repo_name: RepoName) -> str:
        """Get the current branch name for a repository.

        Args:
            repo_name: Name of the repository.

        Returns:
            Name of the current branch, or commit hash if detached HEAD.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
        """
        ...

    def has_uncommitted_changes(self, repo_name: RepoName) -> bool:
        """Check if a repository has uncommitted changes.

        Checks for staged changes, unstaged modifications, and untracked files.

        Args:
            repo_name: Name of the repository.

        Returns:
            True if there are uncommitted changes.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
        """
        ...

    def get_modified_repos(self) -> list[RepoName]:
        """Get list of repositories with uncommitted changes.

        Scans all repositories in the repos directory and returns those
        with uncommitted changes.

        Returns:
            List of repository names with uncommitted changes, sorted alphabetically.
        """
        ...

    def get_unpushed_repos(self, remote: str | None = None) -> list[RepoName]:
        """Get repositories whose current branch has commits not on its remote.

        Returns:
            List of repository names with unpushed commits, sorted alphabetically.
        """
        ...

    def has_unmerged_changes(
        self, repo_name: RepoName, base: BranchName, remote: str = "origin"
    ) -> bool:
        """Whether the current branch has work that is not on the base branch yet."""
        ...

    def get_head_sha(self, repo_name: RepoName) -> str:
        """Full SHA of the current HEAD commit."""
        ...

    def resolve_base_ref(
        self, repo_name: RepoName, base: BranchName, remote: str = "origin"
    ) -> str:
        """Fetch the base branch and return ``<remote>/<base>``, else local ``base``.

        Raises:
            BranchNotFoundError: If neither ref exists.
        """
        ...

    def changed_files_not_in_base(self, repo_name: RepoName, base_ref: str) -> list[str]:
        """Files the branch touched whose branch version differs from ``base_ref``."""
        ...

    def commits_not_in_base(self, repo_name: RepoName, base_ref: str) -> list[str]:
        """``"<short sha> <subject>"`` for branch commits whose work isn't on ``base_ref``."""
        ...

    def pending_diff_start(self, repo_name: RepoName, base_ref: str) -> str:
        """Commit to diff ``HEAD`` against to show only work not on ``base_ref``."""
        ...

    def create_branch(
        self,
        repo_name: RepoName,
        branch_name: BranchName,
        from_branch: BranchName | None = None,
    ) -> None:
        """Create and checkout a new branch.

        Args:
            repo_name: Name of the repository.
            branch_name: Name of the new branch to create.
            from_branch: Optional base branch. Defaults to current branch.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
            BranchNotFoundError: If the base branch doesn't exist.
            GitError: If branch creation fails.
        """
        ...

    def checkout_branch(self, repo_name: RepoName, branch_name: BranchName) -> None:
        """Checkout an existing branch.

        Args:
            repo_name: Name of the repository.
            branch_name: Name of the branch to checkout.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
            BranchNotFoundError: If the branch doesn't exist.
        """
        ...

    def pull(self, repo_name: RepoName, remote: RemoteName = "origin") -> None:
        """Pull latest changes from remote.

        Args:
            repo_name: Name of the repository.
            remote: Name of the remote. Defaults to "origin".

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
            RemoteOperationError: If the pull fails.
        """
        ...

    def pull_skip_reason(self, repo_name: RepoName) -> str | None:
        """Why a pull of the current branch cannot work, if it cannot.

        Args:
            repo_name: Name of the repository.

        Returns:
            A short reason (detached HEAD, never pushed, upstream gone), or None.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
        """
        ...

    def push(
        self,
        repo_name: RepoName,
        remote: RemoteName = "origin",
        set_upstream: bool = False,
    ) -> None:
        """Push changes to remote.

        Args:
            repo_name: Name of the repository.
            remote: Name of the remote. Defaults to "origin".
            set_upstream: Whether to set upstream tracking. Defaults to False.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
            RemoteOperationError: If the push fails.
        """
        ...

    def fetch(
        self, repo_name: RepoName, remote: RemoteName = "origin", *, prune: bool = False
    ) -> None:
        """Fetch updates from remote without merging.

        Args:
            repo_name: Name of the repository.
            remote: Name of the remote. Defaults to "origin".
            prune: Also drop remote-tracking refs whose branch was deleted on
                the remote, as ``git fetch --prune`` does.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
            RemoteOperationError: If the fetch fails.
        """
        ...

    def clone_repo(
        self,
        url: str,
        repo_name: RepoName,
        branch: BranchName | None = None,
    ) -> Path:
        """Clone a repository from a URL.

        Args:
            url: Git URL to clone from.
            repo_name: Name to give the cloned repository.
            branch: Optional branch to checkout after cloning.

        Returns:
            Path to the cloned repository.

        Raises:
            CloneError: If cloning fails (network issues, auth, etc.).
            FileExistsError: If the target directory already exists.
        """
        ...

    def get_diff_summary(
        self,
        repo_name: RepoName,
        staged_only: bool = False,
    ) -> DiffSummary:
        """Get summary of changes in a repository.

        Args:
            repo_name: Name of the repository.
            staged_only: If True, only include staged changes.

        Returns:
            DiffSummary with change statistics.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
        """
        ...

    def get_remote_url(
        self,
        repo_name: RepoName,
        remote: RemoteName = "origin",
    ) -> str | None:
        """Get the URL of a remote.

        Args:
            repo_name: Name of the repository.
            remote: Name of the remote. Defaults to "origin".

        Returns:
            Remote URL, or None if the remote doesn't exist.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
        """
        ...

    def has_remote_branch(
        self,
        repo_name: RepoName,
        branch_name: BranchName,
        remote: RemoteName = "origin",
    ) -> bool:
        """Check if a branch exists on the remote.

        Args:
            repo_name: Name of the repository.
            branch_name: Name of the branch to check.
            remote: Name of the remote. Defaults to "origin".

        Returns:
            True if the branch exists on the remote.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
        """
        ...

    def list_branches(
        self,
        repo_name: RepoName,
        include_remote: bool = False,
    ) -> list[BranchName]:
        """List all branches in a repository.

        Args:
            repo_name: Name of the repository.
            include_remote: Whether to include remote tracking branches.

        Returns:
            List of branch names, sorted alphabetically.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
        """
        ...

    def get_commit_log(
        self,
        repo_name: RepoName,
        max_count: int = 10,
        branch: BranchName | None = None,
    ) -> list[CommitLogEntry]:
        """Get recent commit log entries.

        Args:
            repo_name: Name of the repository.
            max_count: Maximum number of commits to return.
            branch: Optional branch name. Defaults to current branch.

        Returns:
            List of commit dictionaries with 'hash', 'author', 'date', 'message'.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
        """
        ...


@runtime_checkable
class GitHubOperationsProtocol(Protocol):
    """Protocol defining the interface for GitHub operations.

    This protocol specifies the methods that any GitHub operations implementation
    must provide. The concrete implementation is `GitHubOperations` in `github_ops.py`.

    Implementations should handle:
    - GitHub CLI authentication checking
    - Pull request creation and management
    - PR review status retrieval
    - Cross-repo PR linking

    Attributes:
        workspace_root: Root directory of the workspace.
        repos_dir: Directory containing repository checkouts.

    Example:
        >>> # Type hint a function to accept any GitHub operations implementation
        >>> def create_feature_pr(
        ...     gh_ops: GitHubOperationsProtocol,
        ...     repo_name: str,
        ...     title: str,
        ... ) -> PRInfo:
        ...     if gh_ops.check_gh_auth():
        ...         can_create, error = gh_ops.can_create_pr(repo_name)
        ...         if can_create:
        ...             return gh_ops.create_pr(repo_name, title, "PR body")
        ...     raise RuntimeError("Cannot create PR")
    """

    workspace_root: Path
    repos_dir: Path

    def check_gh_auth(self) -> bool:
        """Check if gh CLI is authenticated.

        Returns:
            True if gh CLI is authenticated, False otherwise.
        """
        ...

    def check_gh_installed(self) -> bool:
        """Check if gh CLI is installed.

        Returns:
            True if gh CLI is installed, False otherwise.
        """
        ...

    def can_create_pr(self, repo_name: RepoName) -> tuple[bool, str | None]:
        """Check if a PR can be created for this repo.

        Performs multiple checks to ensure a PR can be created:
        1. Repository directory exists
        2. Has a git remote
        3. Current branch is not main/master
        4. Branch is pushed to remote
        5. No existing PR for this branch

        Args:
            repo_name: The name of the repository.

        Returns:
            Tuple of (can_create, error_message). If can_create is True,
            error_message is None.
        """
        ...

    def get_current_branch(self, repo_name: RepoName) -> BranchName | None:
        """Get the current branch name for a repository.

        Args:
            repo_name: The name of the repository.

        Returns:
            The current branch name, or None if not on a branch.
        """
        ...

    def get_pr_for_branch(
        self,
        repo_name: RepoName,
        branch: BranchName,
    ) -> PRInfo | None:
        """Get existing PR for a branch.

        Args:
            repo_name: The name of the repository.
            branch: The branch name to check for PRs.

        Returns:
            PRInfo if a PR exists for the branch, None otherwise.
        """
        ...

    def get_merged_pr_heads(self, repo_name: RepoName, branch: str) -> list[str]:
        """Head commit SHAs of merged PRs opened from ``branch`` (empty if none)."""
        ...

    def create_pr(
        self,
        repo_name: RepoName,
        title: str,
        body: str,
        base: BranchName = "main",
        draft: bool = False,
    ) -> PRInfo:
        """Create a pull request.

        Args:
            repo_name: The name of the repository.
            title: The PR title.
            body: The PR description/body.
            base: The base branch to merge into (default: "main").
            draft: Whether to create a draft PR (default: False).

        Returns:
            PRInfo with details about the created PR.

        Raises:
            RepositoryNotFoundError: If the repository directory is not found.
            PRCreationError: If PR creation fails.
        """
        ...

    def create_prs_linked(
        self,
        repo_names: Sequence[RepoName],
        title: str,
        body: str,
        pr_template: str | None = None,
        base: BranchName = "main",
        draft: bool = False,
    ) -> dict[RepoName, PRInfo]:
        """Create PRs in multiple repos with cross-linking.

        Creates PRs in dependency order. Each subsequent PR's body includes
        links to previously created PRs in other repos.

        Args:
            repo_names: List of repository names to create PRs in.
            title: The PR title (used for all PRs).
            body: The PR description/body (base template for all PRs).
            pr_template: Optional template to use for PR body formatting.
            base: The base branch to merge into (default: "main").
            draft: Whether to create draft PRs (default: False).

        Returns:
            Dictionary mapping repository names to their PRInfo objects.

        Raises:
            PRCreationError: If PR creation fails for any repository.
        """
        ...

    def update_pr_body(
        self,
        repo_name: RepoName,
        pr_number: int,
        new_body: str,
    ) -> None:
        """Update PR description.

        Args:
            repo_name: The name of the repository.
            pr_number: The PR number to update.
            new_body: The new PR description/body.

        Raises:
            RepositoryNotFoundError: If the repository directory is not found.
            PRUpdateError: If the update fails.
        """
        ...

    def update_pr_title(
        self,
        repo_name: RepoName,
        pr_number: int,
        new_title: str,
    ) -> None:
        """Update PR title.

        Args:
            repo_name: The name of the repository.
            pr_number: The PR number to update.
            new_title: The new PR title.

        Raises:
            RepositoryNotFoundError: If the repository directory is not found.
            PRUpdateError: If the update fails.
        """
        ...

    def get_pr_body(
        self,
        repo_name: RepoName,
        pr_number: int,
    ) -> str | None:
        """Get the current body of a PR.

        Args:
            repo_name: The name of the repository.
            pr_number: The PR number.

        Returns:
            The PR body text, or None if not found.
        """
        ...

    def get_default_branch(self, repo_name: RepoName) -> BranchName:
        """Get default branch (main or master).

        Args:
            repo_name: The name of the repository.

        Returns:
            The default branch name (usually "main" or "master").

        Raises:
            RepositoryNotFoundError: If the repository directory is not found.
        """
        ...

    def get_pr_status(
        self,
        repo_name: RepoName,
        pr_number: int,
    ) -> PRInfo | None:
        """Get status of an existing PR.

        Args:
            repo_name: The name of the repository.
            pr_number: The PR number.

        Returns:
            PRInfo with current status, or None if PR not found.
        """
        ...

    def get_pr_review_status(
        self,
        repo_name: RepoName,
        pr_number: int,
    ) -> PRReviewStatus | None:
        """Get review status for a PR.

        Fetches review status, check runs, and merge readiness information
        for a specific pull request.

        Args:
            repo_name: The name of the repository.
            pr_number: The PR number.

        Returns:
            PRReviewStatus with all review/check data, or None if PR not found.
        """
        ...

    def get_pr_checks(
        self,
        repo_name: RepoName,
        pr_number: int,
    ) -> list[CheckRun]:
        """Get all check runs for a PR.

        Args:
            repo_name: The name of the repository.
            pr_number: The PR number.

        Returns:
            List of CheckRun objects for the PR.
        """
        ...

    def get_current_branch_pr_status(
        self,
        repo_name: RepoName,
    ) -> PRReviewStatus | None:
        """Get review status for the PR on the current branch.

        Convenience method that finds the PR for the current branch and
        returns its review status.

        Args:
            repo_name: The name of the repository.

        Returns:
            PRReviewStatus for the current branch's PR, or None if no PR exists.
        """
        ...

    def merge_pr(
        self,
        repo_name: RepoName,
        pr_number: int,
        merge_method: MergeMethod = "squash",
        delete_branch: bool = False,
        auto: bool = False,
    ) -> None:
        """Merge a pull request.

        Args:
            repo_name: The name of the repository.
            pr_number: The PR number to merge.
            merge_method: Merge method (squash, merge, rebase). Default: squash.
            delete_branch: Whether to delete the branch after merge.
            auto: If True, enable auto-merge (merges when checks pass).

        Raises:
            RepositoryNotFoundError: If the repository directory is not found.
            PRUpdateError: If the merge fails.
            MergeConflictError: If there are merge conflicts.
            MergeBlockedError: If merge is blocked by reviews or checks.
        """
        ...


__all__ = [
    "GitHubOperationsProtocol",
    "GitOperationsProtocol",
]
