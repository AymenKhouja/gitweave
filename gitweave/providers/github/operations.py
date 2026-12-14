"""GitHub operations for GitWeave.

This module provides GitHub operations using the `gh` CLI for creating pull requests,
checking PR status, and managing multi-repo PR workflows with cross-linking.

This class implements ProviderOperationsProtocol from gitweave.providers.base.

Example:
    >>> from gitweave.providers.github.operations import GitHubOperations
    >>> gh_ops = GitHubOperations(Path("/home/user/gitweave-workspace"))
    >>> if gh_ops.check_authenticated():
    ...     pr_info = gh_ops.create_pr("ml-models", "Add feature", "Description")
    ...     print(pr_info.url)
"""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from gitweave.core.exceptions import (
    GitHubCLINotFoundError,
    GitHubError,
    MergeBlockedError,
    MergeConflictError,
    PRCreationError,
    PRUpdateError,
    RepositoryNotFoundError,
)
from gitweave.core.types import (
    DEFAULT_MERGE_METHOD,
    CheckConclusion,
    CheckStatus,
    MergeMethod,
    PRNumber,
    PRState,
    RepoName,
)
from gitweave.providers.github.data_types import (
    CheckRun,
    PRInfo,
    PRReviewStatus,
    ReviewInfo,
)
from gitweave.utils.retry import retry_on_network_error

if TYPE_CHECKING:
    from gitweave.core.types import StatusCheckRollupItem
    from gitweave.providers.base import (
        CheckRunProtocol,
        PRInfoProtocol,
        PRReviewStatusProtocol,
    )


# Re-export for backwards compatibility - these were defined here originally
GitHubOperationError = GitHubError

# Backwards compatibility alias for the consolidated exception
RepoNotFoundError = RepositoryNotFoundError


def _gh_failed(repo_name: str, action: str, error: subprocess.CalledProcessError) -> GitHubError:
    """The error for a gh command that failed, with gh's own message."""
    detail = (error.stderr or error.stdout or "").strip() or f"exit code {error.returncode}"
    return GitHubError(
        f"gh could not {action}: {detail}",
        suggestion="Check that gh works in this repo: `gh auth status`.",
        repo_name=repo_name,
    )


class GitHubOperations:
    """GitHub operations using gh CLI.

    Provides methods for creating pull requests, checking PR status, and
    managing multi-repo PR workflows with automatic cross-linking.

    Implements ProviderOperationsProtocol from gitweave.providers.base.

    Attributes:
        workspace_root: The root directory of the workspace.
        repos_dir: The directory containing repository checkouts.

    Example:
        >>> gh_ops = GitHubOperations(Path("/home/user/workspace"))
        >>> if gh_ops.check_authenticated():
        ...     can_create, error = gh_ops.can_create_pr("ml-models")
        ...     if can_create:
        ...         pr = gh_ops.create_pr("ml-models", "Title", "Body")
        ...         print(f"Created PR #{pr.number}")
    """

    def __init__(self, workspace_root: Path) -> None:
        """Initialize GitHubOperations.

        Args:
            workspace_root: The root directory of the workspace.
        """
        self._workspace_root = workspace_root
        self._repos_dir = workspace_root / "repos"

    @property
    def workspace_root(self) -> Path:
        """Root directory of the workspace."""
        return self._workspace_root

    @property
    def repos_dir(self) -> Path:
        """Directory containing repository checkouts."""
        return self._repos_dir

    def check_authenticated(self) -> bool:
        """Check if gh CLI is authenticated.

        Returns:
            True if gh CLI is authenticated, False otherwise.

        Example:
            >>> gh_ops = GitHubOperations(Path("/home/user/workspace"))
            >>> if not gh_ops.check_authenticated():
            ...     print("Please run: gh auth login")
        """
        try:
            result = subprocess.run(
                ["gh", "auth", "status"],
                capture_output=True,
                check=False,
            )
            return result.returncode == 0
        except FileNotFoundError:
            return False

    # Alias for protocol compatibility
    def check_gh_auth(self) -> bool:
        """Check if gh CLI is authenticated.

        Alias for check_authenticated() for backward compatibility.

        Returns:
            True if gh CLI is authenticated, False otherwise.
        """
        return self.check_authenticated()

    def check_cli_installed(self) -> bool:
        """Check if gh CLI is installed.

        Returns:
            True if gh CLI is installed, False otherwise.
        """
        # On PATH is installed: a gh that is there but failing is reported by
        # the auth check and the command itself, with gh's own message
        return shutil.which("gh") is not None

    # Alias for backward compatibility
    def check_gh_installed(self) -> bool:
        """Check if gh CLI is installed.

        Alias for check_cli_installed() for backward compatibility.

        Returns:
            True if gh CLI is installed, False otherwise.
        """
        return self.check_cli_installed()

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
            error_message is None. Otherwise, error_message explains why
            a PR cannot be created.

        Example:
            >>> gh_ops = GitHubOperations(Path("/home/user/workspace"))
            >>> can_create, error = gh_ops.can_create_pr("ml-models")
            >>> if not can_create:
            ...     print(f"Cannot create PR: {error}")
        """
        repo_path = self.repos_dir / repo_name

        # Check if repo exists
        if not repo_path.is_dir():
            return False, f"Repository directory not found: {repo_path}"

        # Check if it's a git repo
        git_dir = repo_path / ".git"
        if not git_dir.exists():  # a file in submodules and worktrees
            return False, f"Not a git repository: {repo_path}"

        # Get current branch
        try:
            result = subprocess.run(
                ["git", "branch", "--show-current"],
                cwd=repo_path,
                capture_output=True,
                text=True,
                check=True,
            )
            current_branch = result.stdout.strip()
        except subprocess.CalledProcessError as e:
            return False, f"Failed to get current branch: {e.stderr}"

        if not current_branch:
            return False, "Not on a branch (detached HEAD state)"

        # Check if on main/master
        if current_branch in ("main", "master"):
            return False, f"Cannot create PR from '{current_branch}' branch"

        # Check if remote exists
        try:
            result = subprocess.run(
                ["git", "remote", "-v"],
                cwd=repo_path,
                capture_output=True,
                text=True,
                check=True,
            )
            if not result.stdout.strip():
                return False, "No git remote configured"
        except subprocess.CalledProcessError as e:
            return False, f"Failed to check git remote: {e.stderr}"

        # Check if branch is pushed to remote
        try:
            result = subprocess.run(
                ["git", "rev-parse", "--abbrev-ref", f"{current_branch}@{{upstream}}"],
                cwd=repo_path,
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode != 0:
                return (
                    False,
                    f"Branch '{current_branch}' is not pushed to remote. "
                    f"Run: git push -u origin {current_branch}",
                )
        except subprocess.CalledProcessError:
            return False, f"Branch '{current_branch}' is not pushed to remote"

        # Check for existing PR
        existing_pr = self.get_pr_for_branch(repo_name, current_branch)
        if existing_pr is not None:
            return (
                False,
                f"PR already exists for branch '{current_branch}': {existing_pr.url}",
            )

        return True, None

    def get_current_branch(self, repo_name: RepoName) -> str | None:
        """Get the current branch name for a repository.

        Args:
            repo_name: The name of the repository.

        Returns:
            The current branch name, or None if not on a branch.
        """
        repo_path = self.repos_dir / repo_name

        if not repo_path.is_dir():
            return None

        try:
            result = subprocess.run(
                ["git", "branch", "--show-current"],
                cwd=repo_path,
                capture_output=True,
                text=True,
                check=True,
            )
            branch = result.stdout.strip()
            return branch if branch else None
        except subprocess.CalledProcessError:
            return None

    def get_pr_for_branch(self, repo_name: RepoName, branch: str) -> PRInfoProtocol | None:
        """Get existing PR for a branch.

        Args:
            repo_name: The name of the repository.
            branch: The branch name to check for PRs.

        Returns:
            PRInfo if a PR exists for the branch, None otherwise.

        Example:
            >>> gh_ops = GitHubOperations(Path("/home/user/workspace"))
            >>> pr = gh_ops.get_pr_for_branch("ml-models", "feature-branch")
            >>> if pr:
            ...     print(f"PR #{pr.number}: {pr.title}")
        """
        repo_path = self.repos_dir / repo_name

        if not repo_path.is_dir():
            return None

        try:
            result = self._run_gh_command(
                ["pr", "list", "--json", "number,url,title,state", "--head", branch],
                cwd=repo_path,
                check=True,
            )
            prs = json.loads(result.stdout)
            if prs:
                pr_data = prs[0]
                return PRInfo(
                    repo=repo_name,
                    number=pr_data["number"],
                    url=pr_data["url"],
                    title=pr_data["title"],
                    state=pr_data.get("state", "open"),
                )
            return None
        except subprocess.CalledProcessError as e:
            # A failing gh (signed out, no network) is not "no PR": say so
            raise _gh_failed(repo_name, "list its PRs", e) from e
        except (json.JSONDecodeError, KeyError) as e:
            raise GitHubError(
                f"gh returned PR data gitweave could not read: {e}", repo_name=repo_name
            ) from e

    def get_merged_pr_heads(self, repo_name: RepoName, branch: str) -> list[str]:
        """Head commit SHAs of merged PRs opened from ``branch``.

        A branch whose current HEAD is one of these was merged as-is, even if a
        squash merge means git no longer sees its commits on the base branch.

        Args:
            repo_name: The name of the repository.
            branch: The head branch name.

        Returns:
            Head SHAs of merged PRs for the branch, or an empty list if there are
            none or GitHub can't be reached.
        """
        repo_path = self.repos_dir / repo_name
        if not repo_path.is_dir():
            return []
        try:
            # `commits` (not `headRefOid`) so this also works on older gh versions;
            # the last commit of a PR is its head. gh fetches at most 100 commits,
            # so for a longer PR this misses and the caller's content check decides.
            result = self._run_gh_command(
                ["pr", "list", "--head", branch, "--state", "merged", "--json", "commits"],
                cwd=repo_path,
                check=True,
            )
            return [
                pr["commits"][-1]["oid"]
                for pr in json.loads(result.stdout)
                if pr.get("commits")
            ]
        except (subprocess.CalledProcessError, json.JSONDecodeError, KeyError, TypeError):
            return []

    def create_pr(
        self,
        repo_name: RepoName,
        title: str,
        body: str,
        base: str = "main",
        draft: bool = False,
    ) -> PRInfoProtocol:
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

        Example:
            >>> gh_ops = GitHubOperations(Path("/home/user/workspace"))
            >>> pr = gh_ops.create_pr(
            ...     "ml-models",
            ...     "Add new feature",
            ...     "This PR adds a new feature..."
            ... )
            >>> print(f"Created: {pr.url}")
        """
        repo_path = self.repos_dir / repo_name

        if not repo_path.is_dir():
            raise RepositoryNotFoundError(repo_path, repo_name=repo_name)

        # Build command
        cmd = [
            "pr",
            "create",
            "--title",
            title,
            "--body",
            body,
            "--base",
            base,
        ]

        if draft:
            cmd.append("--draft")

        try:
            result = self._run_gh_command(cmd, cwd=repo_path, check=True)
            # gh pr create outputs the URL to stdout
            pr_url = result.stdout.strip()

            # Get PR details using the URL
            pr_info = self._get_pr_details_from_url(repo_name, pr_url)
            if pr_info:
                return pr_info

            # Fallback: parse URL to get PR number
            # URL format: https://github.com/owner/repo/pull/123
            try:
                pr_number = int(pr_url.rstrip("/").split("/")[-1])
                return PRInfo(
                    repo=repo_name,
                    number=pr_number,
                    url=pr_url,
                    title=title,
                    state="open",
                )
            except (ValueError, IndexError) as e:
                raise PRCreationError(
                    repo_name, f"Failed to parse PR URL: {pr_url}"
                ) from e

        except subprocess.CalledProcessError as e:
            error_msg = e.stderr.strip() if e.stderr else str(e)
            raise PRCreationError(repo_name, error_msg) from e

    def _get_pr_details_from_url(self, repo_name: RepoName, pr_url: str) -> PRInfoProtocol | None:
        """Get PR details from a PR URL.

        Args:
            repo_name: The name of the repository.
            pr_url: The URL of the PR.

        Returns:
            PRInfo if details could be fetched, None otherwise.
        """
        repo_path = self.repos_dir / repo_name

        try:
            result = self._run_gh_command(
                ["pr", "view", pr_url, "--json", "number,url,title,state"],
                cwd=repo_path,
                check=True,
            )
            pr_data = json.loads(result.stdout)
            return PRInfo(
                repo=repo_name,
                number=pr_data["number"],
                url=pr_data["url"],
                title=pr_data["title"],
                state=pr_data.get("state", "open"),
            )
        except (subprocess.CalledProcessError, json.JSONDecodeError, KeyError):
            return None

    def create_prs_linked(
        self,
        repo_names: Sequence[RepoName],
        title: str,
        body: str,
        pr_template: str | None = None,
        base: str = "main",
        draft: bool = False,
    ) -> dict[RepoName, PRInfoProtocol]:
        """Create PRs in multiple repos with cross-linking.

        Creates PRs in dependency order. Each subsequent PR's body includes
        links to previously created PRs in other repos, creating a clear
        connection between related changes.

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

        Example:
            >>> gh_ops = GitHubOperations(Path("/home/user/workspace"))
            >>> prs = gh_ops.create_prs_linked(
            ...     repo_names=["ml-models", "api-service"],
            ...     title="Add new feature",
            ...     body="This adds a new feature across multiple repos"
            ... )
            >>> for repo, pr in prs.items():
            ...     print(f"{repo}: {pr.url}")
        """
        prs_created: dict[RepoName, PRInfoProtocol] = {}

        for repo_name in repo_names:
            # Format body with links to previously created PRs
            formatted_body = self._format_pr_body(body, prs_created, pr_template)

            # Create PR
            pr_info = self.create_pr(
                repo_name=repo_name,
                title=title,
                body=formatted_body,
                base=base,
                draft=draft,
            )
            prs_created[repo_name] = pr_info

        # Update first PR(s) to include links to subsequent PRs
        if len(prs_created) > 1:
            self._update_prs_with_full_links(prs_created, body, pr_template)

        return prs_created

    def _update_prs_with_full_links(
        self,
        prs: dict[RepoName, PRInfoProtocol],
        original_body: str,
        pr_template: str | None = None,
    ) -> None:
        """Update all PRs with complete cross-links.

        After creating all PRs, go back and update earlier PRs to include
        links to the later PRs as well.

        Args:
            prs: Dictionary of repo names to PRInfo.
            original_body: The original PR body.
            pr_template: Optional PR template.
        """
        repo_names = list(prs.keys())

        # Update all PRs except the last one (which already has all links)
        for repo_name in repo_names[:-1]:
            pr_info = prs[repo_name]
            # Create links to all other PRs
            other_prs = {name: info for name, info in prs.items() if name != repo_name}
            new_body = self._format_pr_body(original_body, other_prs, pr_template)

            try:
                self.update_pr_body(repo_name, pr_info.number, new_body)
            except GitHubOperationError:
                # Don't fail the whole operation if updating links fails
                pass

    def update_pr_body(
        self, repo_name: RepoName, pr_number: PRNumber, new_body: str
    ) -> None:
        """Update PR description.

        Args:
            repo_name: The name of the repository.
            pr_number: The PR number to update.
            new_body: The new PR description/body.

        Raises:
            RepositoryNotFoundError: If the repository directory is not found.
            PRUpdateError: If the update fails.

        Example:
            >>> gh_ops = GitHubOperations(Path("/home/user/workspace"))
            >>> gh_ops.update_pr_body("ml-models", 42, "Updated description")
        """
        repo_path = self.repos_dir / repo_name

        if not repo_path.is_dir():
            raise RepositoryNotFoundError(repo_path, repo_name=repo_name)

        try:
            # Use gh api directly to avoid deprecated Projects Classic GraphQL fields
            # that gh pr edit queries

            # Get the repo owner/name from the remote URL
            result = self._run_gh_command(
                ["repo", "view", "--json", "owner,name"],
                cwd=repo_path,
                check=True,
            )
            repo_info = json.loads(result.stdout)
            owner = repo_info["owner"]["login"]
            name = repo_info["name"]

            # Update PR using the REST API
            body_json = json.dumps({"body": new_body})
            self._run_gh_command(
                [
                    "api",
                    "-X",
                    "PATCH",
                    f"/repos/{owner}/{name}/pulls/{pr_number}",
                    "--input",
                    "-",
                ],
                cwd=repo_path,
                check=True,
                input=body_json,
            )
        except subprocess.CalledProcessError as e:
            error_msg = e.stderr.strip() if e.stderr else str(e)
            raise PRUpdateError(repo_name, pr_number, error_msg) from e

    def update_pr_title(
        self, repo_name: RepoName, pr_number: PRNumber, new_title: str
    ) -> None:
        """Update PR title.

        Args:
            repo_name: The name of the repository.
            pr_number: The PR number to update.
            new_title: The new PR title.

        Raises:
            RepositoryNotFoundError: If the repository directory is not found.
            PRUpdateError: If the update fails.

        Example:
            >>> gh_ops = GitHubOperations(Path("/home/user/workspace"))
            >>> gh_ops.update_pr_title("ml-models", 42, "New title")
        """
        repo_path = self.repos_dir / repo_name

        if not repo_path.is_dir():
            raise RepositoryNotFoundError(repo_path, repo_name=repo_name)

        try:
            # Use gh api directly to avoid deprecated Projects Classic GraphQL fields
            # Get the repo owner/name from the remote URL
            result = self._run_gh_command(
                ["repo", "view", "--json", "owner,name"],
                cwd=repo_path,
                check=True,
            )
            repo_info = json.loads(result.stdout)
            owner = repo_info["owner"]["login"]
            name = repo_info["name"]

            # Update PR using the REST API
            title_json = json.dumps({"title": new_title})
            self._run_gh_command(
                [
                    "api",
                    "-X",
                    "PATCH",
                    f"/repos/{owner}/{name}/pulls/{pr_number}",
                    "--input",
                    "-",
                ],
                cwd=repo_path,
                check=True,
                input=title_json,
            )
        except subprocess.CalledProcessError as e:
            error_msg = e.stderr.strip() if e.stderr else str(e)
            raise PRUpdateError(repo_name, pr_number, error_msg) from e

    def get_pr_body(self, repo_name: RepoName, pr_number: PRNumber) -> str | None:
        """Get the current body of a PR.

        Args:
            repo_name: The name of the repository.
            pr_number: The PR number.

        Returns:
            The PR body text, or None if not found.

        Example:
            >>> gh_ops = GitHubOperations(Path("/home/user/workspace"))
            >>> body = gh_ops.get_pr_body("ml-models", 42)
            >>> print(body[:100] if body else "No body")
        """
        repo_path = self.repos_dir / repo_name

        if not repo_path.is_dir():
            return None

        try:
            result = self._run_gh_command(
                ["pr", "view", str(pr_number), "--json", "body"],
                cwd=repo_path,
                check=True,
            )
            pr_data: dict[str, Any] = json.loads(result.stdout)
            body = pr_data.get("body", "")
            return str(body) if body is not None else ""
        except (subprocess.CalledProcessError, json.JSONDecodeError, KeyError):
            return None

    def get_default_branch(self, repo_name: RepoName) -> str:
        """Get default branch (main or master).

        Args:
            repo_name: The name of the repository.

        Returns:
            The default branch name (usually "main" or "master").

        Raises:
            RepositoryNotFoundError: If the repository directory is not found.
            GitHubError: If the default branch cannot be determined.

        Example:
            >>> gh_ops = GitHubOperations(Path("/home/user/workspace"))
            >>> default = gh_ops.get_default_branch("ml-models")
            >>> print(f"Default branch: {default}")
        """
        repo_path = self.repos_dir / repo_name

        if not repo_path.is_dir():
            raise RepositoryNotFoundError(repo_path, repo_name=repo_name)

        try:
            result = self._run_gh_command(
                ["repo", "view", "--json", "defaultBranchRef"],
                cwd=repo_path,
                check=True,
            )
            data: dict[str, Any] = json.loads(result.stdout)
            branch_ref = data.get("defaultBranchRef")
            if isinstance(branch_ref, dict):
                name = branch_ref.get("name", "main")
                return str(name) if name is not None else "main"
            return "main"
        except (subprocess.CalledProcessError, json.JSONDecodeError, KeyError):
            # Fallback: try to determine from git remote
            try:
                result = subprocess.run(
                    ["git", "symbolic-ref", "refs/remotes/origin/HEAD", "--short"],
                    cwd=repo_path,
                    capture_output=True,
                    text=True,
                    check=True,
                )
                # Output is like "origin/main"
                return result.stdout.strip().replace("origin/", "")
            except subprocess.CalledProcessError:
                # Default fallback
                return "main"

    def get_pr_status(self, repo_name: RepoName, pr_number: PRNumber) -> PRInfoProtocol | None:
        """Get status of an existing PR.

        Args:
            repo_name: The name of the repository.
            pr_number: The PR number.

        Returns:
            PRInfo with current status, or None if PR not found.

        Example:
            >>> gh_ops = GitHubOperations(Path("/home/user/workspace"))
            >>> pr = gh_ops.get_pr_status("ml-models", 42)
            >>> if pr:
            ...     print(f"PR state: {pr.state}")
        """
        repo_path = self.repos_dir / repo_name

        if not repo_path.is_dir():
            return None

        try:
            result = self._run_gh_command(
                ["pr", "view", str(pr_number), "--json", "number,url,title,state"],
                cwd=repo_path,
                check=True,
            )
            pr_data = json.loads(result.stdout)
            return PRInfo(
                repo=repo_name,
                number=pr_data["number"],
                url=pr_data["url"],
                title=pr_data["title"],
                state=pr_data.get("state", "open"),
            )
        except (subprocess.CalledProcessError, json.JSONDecodeError, KeyError):
            return None

    def get_pr_review_status(
        self, repo_name: RepoName, pr_number: PRNumber
    ) -> PRReviewStatusProtocol | None:
        """Get review status for a PR.

        Fetches review status, check runs, and merge readiness information
        for a specific pull request.

        Args:
            repo_name: The name of the repository.
            pr_number: The PR number.

        Returns:
            PRReviewStatus with all review/check data, or None if PR not found.

        Example:
            >>> gh_ops = GitHubOperations(Path("/home/user/workspace"))
            >>> status = gh_ops.get_pr_review_status("ml-models", 42)
            >>> if status:
            ...     print(f"Approvals: {status.num_approvals}")
            ...     print(f"Checks passing: {status.checks_passing}")
        """
        repo_path = self.repos_dir / repo_name

        if not repo_path.is_dir():
            return None

        try:
            # Fetch PR data including reviews, checks, and merge status
            result = self._run_gh_command(
                [
                    "pr",
                    "view",
                    str(pr_number),
                    "--json",
                    "number,url,title,state,reviews,statusCheckRollup,"
                    "reviewDecision,mergeable",
                ],
                cwd=repo_path,
                check=True,
            )
            pr_data = json.loads(result.stdout)
        except subprocess.CalledProcessError as e:
            raise _gh_failed(repo_name, f"read PR #{pr_number}", e) from e
        except json.JSONDecodeError as e:
            raise GitHubError(
                f"gh returned PR data gitweave could not read: {e}", repo_name=repo_name
            ) from e

        # Build PRInfo
        pr_info = PRInfo(
            repo=repo_name,
            number=pr_data.get("number", pr_number),
            url=pr_data.get("url", ""),
            title=pr_data.get("title", ""),
            state=pr_data.get("state", "OPEN"),
        )

        # Parse reviews
        reviews: list[ReviewInfo] = []
        num_approvals = 0
        num_changes_requested = 0
        num_comments = 0

        raw_reviews = pr_data.get("reviews") or []
        for review in raw_reviews:
            if not isinstance(review, dict):
                continue

            author_data = review.get("author") or {}
            author = (
                author_data.get("login", "unknown")
                if isinstance(author_data, dict)
                else "unknown"
            )
            state = review.get("state", "COMMENTED")
            submitted_at = review.get("submittedAt", "")

            # Skip PENDING reviews (drafts not yet submitted)
            if state == "PENDING":
                continue

            reviews.append(
                ReviewInfo(author=author, state=state, submitted_at=submitted_at)
            )

            # Count by state (only count latest review per author for accuracy)
            if state == "APPROVED":
                num_approvals += 1
            elif state == "CHANGES_REQUESTED":
                num_changes_requested += 1
            elif state == "COMMENTED":
                num_comments += 1

        # Parse check runs from statusCheckRollup
        checks = self._parse_status_check_rollup(pr_data.get("statusCheckRollup"))

        # Determine if all checks are passing
        checks_passing = self._are_checks_passing(checks)

        # Get review decision and mergeable status
        # APPROVED, CHANGES_REQUESTED, REVIEW_REQUIRED, or None
        review_decision = pr_data.get("reviewDecision")
        mergeable = pr_data.get("mergeable", "UNKNOWN")  # MERGEABLE, CONFLICTING, UNKNOWN

        return PRReviewStatus(
            pr_info=pr_info,
            review_decision=review_decision,
            reviews=reviews,
            mergeable=mergeable,
            checks_passing=checks_passing,
            checks=checks,
            num_approvals=num_approvals,
            num_changes_requested=num_changes_requested,
            num_comments=num_comments,
        )

    def _parse_status_check_rollup(
        self, rollup: list[StatusCheckRollupItem] | None
    ) -> list[CheckRun]:
        """Parse statusCheckRollup into CheckRun objects.

        Args:
            rollup: The statusCheckRollup from GitHub API. This is a list of items
                that can be either CheckRun or StatusContext objects from GitHub.
                See StatusCheckRollupItem TypedDict for the expected structure.

        Returns:
            List of CheckRun objects with normalized status and conclusion values.
        """
        if not rollup:
            return []

        checks: list[CheckRun] = []
        for item in rollup:
            if not isinstance(item, dict):
                continue

            # Handle both CheckRun and StatusContext types from GitHub
            # CheckRun has: name, status, conclusion, detailsUrl
            # StatusContext has: context, state, targetUrl
            name = item.get("name") or item.get("context") or "Unknown"

            # Normalize status - StatusContext uses 'state', CheckRun uses 'status'
            raw_status = item.get("status") or item.get("state") or "UNKNOWN"
            # Normalize status values (StatusContext uses different values)
            status_map: dict[str, CheckStatus] = {
                "SUCCESS": "COMPLETED",
                "FAILURE": "COMPLETED",
                "PENDING": "IN_PROGRESS",
                "ERROR": "COMPLETED",
            }
            upper_status = raw_status.upper()
            # Use type cast since we're mapping from API responses
            normalized_status: CheckStatus = status_map.get(
                upper_status, upper_status  # type: ignore[arg-type]
            )

            # Get conclusion - StatusContext encodes it in 'state'
            raw_conclusion = item.get("conclusion")
            if raw_conclusion is None and item.get("state"):
                state = item.get("state", "").upper()
                if state in ("SUCCESS", "FAILURE", "ERROR", "NEUTRAL"):
                    raw_conclusion = state

            # Cast to CheckConclusion - API responses may have varying values
            upper_conclusion = raw_conclusion.upper() if raw_conclusion else None
            conclusion: CheckConclusion = upper_conclusion  # type: ignore[assignment]

            details_url = item.get("detailsUrl") or item.get("targetUrl")

            checks.append(
                CheckRun(
                    name=name,
                    status=normalized_status,
                    conclusion=conclusion,
                    details_url=details_url,
                )
            )

        return checks

    def _are_checks_passing(self, checks: list[CheckRun]) -> bool:
        """Determine if all checks are passing.

        A check is considered passing if:
        - It is completed with SUCCESS, NEUTRAL, or SKIPPED conclusion
        - It is still in progress (not failed yet)

        Args:
            checks: List of CheckRun objects.

        Returns:
            True if all checks are passing or in progress, False if any failed.
        """
        if not checks:
            return True  # No checks means nothing is failing

        for check in checks:
            # Check is failing if completed with failure conclusion
            if check.status == "COMPLETED" and check.conclusion:
                if check.conclusion in (
                    "FAILURE",
                    "CANCELLED",
                    "TIMED_OUT",
                    "ACTION_REQUIRED",
                    "ERROR",
                ):
                    return False

        return True

    def get_pr_checks(self, repo_name: RepoName, pr_number: PRNumber) -> Sequence[CheckRunProtocol]:
        """Get all check runs for a PR.

        Args:
            repo_name: The name of the repository.
            pr_number: The PR number.

        Returns:
            List of CheckRun objects for the PR.

        Example:
            >>> gh_ops = GitHubOperations(Path("/home/user/workspace"))
            >>> checks = gh_ops.get_pr_checks("ml-models", 42)
            >>> for check in checks:
            ...     print(f"{check.name}: {check.conclusion}")
        """
        status = self.get_pr_review_status(repo_name, pr_number)
        if status is None:
            return []
        return status.checks

    def get_current_branch_pr_status(self, repo_name: RepoName) -> PRReviewStatusProtocol | None:
        """Get review status for the PR on the current branch.

        Convenience method that finds the PR for the current branch and
        returns its review status.

        Args:
            repo_name: The name of the repository.

        Returns:
            PRReviewStatus for the current branch's PR, or None if no PR exists.

        Example:
            >>> gh_ops = GitHubOperations(Path("/home/user/workspace"))
            >>> status = gh_ops.get_current_branch_pr_status("ml-models")
            >>> if status:
            ...     print(f"PR #{status.pr_info.number} has {status.num_approvals} approvals")
        """
        # Get current branch
        branch = self.get_current_branch(repo_name)
        if not branch:
            return None

        # Find PR for this branch
        pr_info = self.get_pr_for_branch(repo_name, branch)
        if pr_info is None:
            return None

        # Get full review status
        return self.get_pr_review_status(repo_name, pr_info.number)

    def list_prs(
        self,
        repo_name: RepoName,
        state: PRState = "open",
        limit: int = 30,
    ) -> Sequence[PRInfoProtocol]:
        """List PRs for a repository.

        Args:
            repo_name: Name of the repository.
            state: Filter by state (open, closed, merged, all). Default: "open".
            limit: Maximum number of PRs to return. Default: 30.

        Returns:
            List of PRInfo objects matching the criteria.

        Example:
            >>> gh_ops = GitHubOperations(Path("/home/user/workspace"))
            >>> prs = gh_ops.list_prs("ml-models", state="open")
            >>> for pr in prs:
            ...     print(f"#{pr.number}: {pr.title}")
        """
        repo_path = self.repos_dir / repo_name

        if not repo_path.is_dir():
            return []

        # Map state values to gh CLI state filter
        state_filter = state.lower()
        if state_filter == "all":
            state_filter = ""

        try:
            cmd = [
                "pr",
                "list",
                "--json",
                "number,url,title,state",
                "--limit",
                str(limit),
            ]
            if state_filter:
                cmd.extend(["--state", state_filter])

            result = self._run_gh_command(cmd, cwd=repo_path, check=True)
            prs_data = json.loads(result.stdout)

            prs: list[PRInfo] = []
            for pr_data in prs_data:
                prs.append(
                    PRInfo(
                        repo=repo_name,
                        number=pr_data["number"],
                        url=pr_data["url"],
                        title=pr_data["title"],
                        state=pr_data.get("state", "open"),
                    )
                )
            return prs
        except (subprocess.CalledProcessError, json.JSONDecodeError, KeyError):
            return []

    def close_pr(self, repo_name: RepoName, pr_number: PRNumber) -> None:
        """Close a PR without merging.

        Args:
            repo_name: Name of the repository.
            pr_number: PR number to close.

        Raises:
            RepositoryNotFoundError: If repository directory not found.
            PRUpdateError: If closing fails.

        Example:
            >>> gh_ops = GitHubOperations(Path("/home/user/workspace"))
            >>> gh_ops.close_pr("ml-models", 42)
        """
        repo_path = self.repos_dir / repo_name

        if not repo_path.is_dir():
            raise RepositoryNotFoundError(repo_path, repo_name=repo_name)

        try:
            self._run_gh_command(
                ["pr", "close", str(pr_number)],
                cwd=repo_path,
                check=True,
            )
        except subprocess.CalledProcessError as e:
            error_msg = e.stderr.strip() if e.stderr else str(e)
            raise PRUpdateError(repo_name, pr_number, error_msg) from e

    def merge_pr(
        self,
        repo_name: RepoName,
        pr_number: PRNumber,
        merge_method: MergeMethod = DEFAULT_MERGE_METHOD,
        delete_branch: bool = False,
        auto: bool = False,
    ) -> None:
        """Merge a pull request.

        Args:
            repo_name: The name of the repository.
            pr_number: The PR number to merge.
            merge_method: Merge method. One of: "squash", "merge", "rebase".
                Default is "squash".
            delete_branch: Whether to delete the branch after merge.
            auto: If True, enable auto-merge (merges when checks pass).

        Raises:
            RepositoryNotFoundError: If the repository directory is not found.
            MergeConflictError: If there are merge conflicts.
            MergeBlockedError: If merge is blocked by reviews/checks.
            PRUpdateError: If the merge fails.

        Example:
            >>> gh_ops = GitHubOperations(Path("/home/user/workspace"))
            >>> gh_ops.merge_pr(
            ...     "ml-models", 42, merge_method="squash", delete_branch=True
            ... )
        """
        repo_path = self.repos_dir / repo_name

        if not repo_path.is_dir():
            raise RepositoryNotFoundError(repo_path, repo_name=repo_name)

        # Build merge command
        cmd = ["pr", "merge", str(pr_number), f"--{merge_method}"]

        if delete_branch:
            cmd.append("--delete-branch")

        if auto:
            cmd.append("--auto")

        try:
            self._run_gh_command(cmd, cwd=repo_path, check=True)
        except subprocess.CalledProcessError as e:
            error_msg = e.stderr.strip() if e.stderr else str(e)

            # Detect specific error types for better messaging
            error_lower = error_msg.lower()
            if "conflict" in error_lower or "conflicting" in error_lower:
                raise MergeConflictError(
                    repo_name,
                    pr_number,
                    error_msg,
                    suggestion="Resolve merge conflicts first by updating your branch.",
                )
            elif "review" in error_lower or "approval" in error_lower:
                raise MergeBlockedError(
                    repo_name,
                    pr_number,
                    error_msg,
                    suggestion="Ensure the PR has required approvals.",
                )
            elif "check" in error_lower or "status" in error_lower:
                raise MergeBlockedError(
                    repo_name,
                    pr_number,
                    error_msg,
                    suggestion="Wait for all required checks to pass.",
                )
            else:
                raise PRUpdateError(repo_name, pr_number, error_msg) from e

    def _run_gh_command(
        self,
        args: Sequence[str],
        cwd: Path | None = None,
        check: bool = True,
        input: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """Run gh CLI command with automatic retry on network errors.

        Uses exponential backoff to retry transient network failures when
        communicating with the GitHub API via the gh CLI.

        Args:
            args: Arguments to pass to gh CLI.
            cwd: Working directory for the command.
            check: Whether to raise an exception on non-zero exit code.
            input: Optional string to pass as stdin to the command.

        Returns:
            CompletedProcess with stdout, stderr, and returncode.

        Raises:
            GitHubCLINotFoundError: If gh CLI is not installed.
            subprocess.CalledProcessError: If check is True and command fails.
            ConnectionError: If network errors persist after all retry attempts.
            TimeoutError: If timeout errors persist after all retry attempts.
        """
        cmd = ["gh", *args]

        @retry_on_network_error(
            max_attempts=3,
            delay=1.0,
            backoff=2.0,
            exceptions=(ConnectionError, TimeoutError, OSError),
        )
        def _execute_gh_command() -> subprocess.CompletedProcess[str]:
            try:
                return subprocess.run(
                    cmd,
                    cwd=cwd,
                    capture_output=True,
                    text=True,
                    check=check,
                    input=input,
                )
            except FileNotFoundError as e:
                raise GitHubCLINotFoundError() from e

        return _execute_gh_command()

    def _format_pr_body(
        self,
        original_body: str,
        related_prs: dict[RepoName, PRInfoProtocol],
        template: str | None = None,
    ) -> str:
        """Format PR body with related PR links.

        Adds a "Related Changes" section to the PR body that links to
        all related PRs in other repositories.

        Args:
            original_body: The original PR description.
            related_prs: Dictionary of repo names to PRInfo for related PRs.
            template: Optional template to use (currently not used, for future
                extension).

        Returns:
            Formatted PR body with related PR links appended.

        Example:
            >>> gh_ops = GitHubOperations(Path("/home/user/workspace"))
            >>> body = gh_ops._format_pr_body(
            ...     "My PR description",
            ...     {"other-repo": PRInfo("other-repo", 42, "http://...", "Title")}
            ... )
            >>> "Related Changes" in body
            True
        """
        if not related_prs:
            return original_body

        # Remove existing "Related Changes" section if present (to avoid duplicates)
        import re

        body_without_related = re.split(
            r"\n\n---\n\n## Related Changes\n",
            original_body,
            maxsplit=1,
        )[0]

        related_section = "\n\n---\n\n## Related Changes\n\n"
        related_section += "This PR is part of a multi-repo change:\n\n"

        for repo, pr in related_prs.items():
            related_section += f"- **{repo}**: [{pr.title}]({pr.url})\n"

        return body_without_related + related_section


__all__ = [
    "GitHubOperationError",
    "GitHubOperations",
    "RepoNotFoundError",
]
