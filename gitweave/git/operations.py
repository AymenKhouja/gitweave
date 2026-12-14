"""Git operations abstraction layer for GitWeave.

This module provides a high-level interface to git operations using GitPython.
It wraps common git commands for repository management, status checking, and
branch operations.

Example:
    >>> from pathlib import Path
    >>> git_ops = GitOperations(Path("/home/user/gitweave-workspace"))
    >>> status = git_ops.get_status("ml-models")
    >>> print(f"Branch: {status.current_branch}, Dirty: {status.is_dirty}")
"""

from __future__ import annotations

import contextlib
import logging
import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Final

from git.exc import GitCommandError, InvalidGitRepositoryError
from git.remote import PushInfo, RemoteProgress

from git import Repo
from gitweave.core.config import ConfigManager
from gitweave.core.exceptions import (
    BranchNotFoundError,
    CloneError,
    GitBinaryNotFoundError,
    GitError,
    RemoteOperationError,
    RepositoryNotFoundError,
)
from gitweave.core.types import (
    BranchName,
    CommitLogEntry,
    RepoName,
)
from gitweave.utils.retry import retry_on_network_error

if TYPE_CHECKING:
    from collections.abc import Callable

    from git.diff import Diff
    from git.objects import Commit
    from git.remote import PushInfoList, Remote

logger = logging.getLogger(__name__)

_real_git_path: str | None = None


def find_real_git() -> str:
    """Find the real git binary on PATH, skipping gitweave itself.

    Checks the GITWEAVE_GIT_PATH environment variable first, then searches
    PATH for a git executable that does not resolve to the gitweave entry point.

    Returns:
        Absolute path to the real git binary.

    Raises:
        GitBinaryNotFoundError: If no real git binary can be found.
    """
    env_path = os.environ.get("GITWEAVE_GIT_PATH")
    if env_path and Path(env_path).is_file() and os.access(env_path, os.X_OK):
        return env_path

    our_real = str(Path(sys.argv[0]).resolve()) if sys.argv else ""

    for directory in os.environ.get("PATH", "").split(os.pathsep):
        candidate = str(Path(directory) / "git")
        if Path(candidate).is_file() and os.access(candidate, os.X_OK):
            if str(Path(candidate).resolve()) == our_real:
                continue
            return candidate

    raise GitBinaryNotFoundError()


def get_real_git() -> str:
    """Return cached real git path, or find and cache it.

    Returns:
        Absolute path to the real git binary.

    Raises:
        GitBinaryNotFoundError: If no real git binary can be found.
    """
    global _real_git_path  # noqa: PLW0603
    if _real_git_path is None:
        _real_git_path = find_real_git()
    return _real_git_path


# What git prints when the remote cannot be reached, as opposed to a refusal
# (diverged branches, no upstream, a missing ref) that a retry cannot fix.
_NETWORK_FAILURE_HINTS: Final = (
    "could not resolve host",
    "connection timed out",
    "operation timed out",
    "connection refused",
    "connection reset",
    "network is unreachable",
    "temporary failure in name resolution",
    "early eof",
    "rpc failed",
)


def git_message(error: GitCommandError) -> str:
    """Return git's own words for a failed command, without GitPython's wrapping or hints."""
    text = str(error.stderr or "").strip()
    if text.startswith("stderr:"):
        text = text.removeprefix("stderr:").strip().strip("'").strip()
    lines = [line.strip() for line in text.splitlines()]
    kept = [line for line in lines if line and not line.startswith("hint:")]
    return " ".join(kept) or f"git exited with code {error.status}"


def _is_network_failure(message: str) -> bool:
    """Whether git's message says the remote could not be reached."""
    lowered = message.lower()
    return any(hint in lowered for hint in _NETWORK_FAILURE_HINTS)


class _TransientGitError(Exception):
    """A git command that failed to reach the remote: worth another try."""

    def __init__(self, error: GitCommandError, message: str | None = None) -> None:
        self.message = message or git_message(error)
        super().__init__(self.message)
        self.error = error


class _StderrRecorder(RemoteProgress):
    """Keeps what git prints on stderr, in order, minus progress meters.

    GitPython keeps only the ``error:``/``fatal:`` lines of a failed push, which
    cuts git's message after its first line. This keeps every line.
    """

    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def new_message_handler(self) -> Callable[[str], None]:
        """Wrap GitPython's handler to record each non-progress line as it arrives."""
        parse = super().new_message_handler()

        def handler(line: str) -> None:
            errors, others = len(self.error_lines), len(self.other_lines)
            parse(line)
            if len(self.error_lines) > errors:
                self.lines.append(self.error_lines[-1])
            elif len(self.other_lines) > others:
                self.lines.append(self.other_lines[-1])

        return handler

    @property
    def message(self) -> str:
        """Git's full stderr text, blank lines at the ends dropped."""
        return "\n".join(self.lines).strip()


@dataclass(slots=True)
class GitStatus:
    """Git repository status information.

    Attributes:
        repo_name: Name of the repository.
        current_branch: Name of the current branch (or short commit hash if detached).
        is_dirty: Whether the repository has uncommitted changes.
        untracked_files: List of untracked file paths.
        modified_files: List of modified but unstaged file paths.
        staged_files: List of staged file paths.
        ahead: Number of commits ahead of remote tracking branch.
        behind: Number of commits behind remote tracking branch.
        has_remote: Whether the repository has a remote configured.
    """

    repo_name: RepoName
    current_branch: BranchName
    is_dirty: bool
    untracked_files: list[str] = field(default_factory=list)
    modified_files: list[str] = field(default_factory=list)
    staged_files: list[str] = field(default_factory=list)
    ahead: int = 0
    behind: int = 0
    has_remote: bool = True


@dataclass(slots=True)
class DiffSummary:
    """Summary of git diff statistics.

    Attributes:
        repo_name: Name of the repository.
        files_changed: Number of files changed.
        insertions: Number of lines inserted.
        deletions: Number of lines deleted.
        files: List of changed file paths.
    """

    repo_name: RepoName
    files_changed: int
    insertions: int
    deletions: int
    files: list[str] = field(default_factory=list)


class GitOperations:
    """Git operations using GitPython.

    Provides a high-level interface for common git operations including
    cloning, status checking, branch management, and remote operations.

    Attributes:
        workspace_root: Root directory of the workspace.
        repos_dir: Directory containing all repositories.

    Example:
        >>> git_ops = GitOperations(Path("/home/user/gitweave-workspace"))
        >>> git_ops.clone_repo("git@github.com:org/repo.git", "my-repo")
        >>> status = git_ops.get_status("my-repo")
        >>> print(status.current_branch)
    """

    def __init__(self, workspace_root: Path) -> None:
        """Initialize GitOperations with workspace root.

        Args:
            workspace_root: Root directory of the workspace.
        """
        self.workspace_root = workspace_root
        self.repos_dir = workspace_root / "repos"

    def get_repo(self, repo_name: str) -> Repo:
        """Get GitPython Repo object for a repository.

        Args:
            repo_name: Name of the repository.

        Returns:
            GitPython Repo object.

        Raises:
            RepositoryNotFoundError: If the repository path doesn't exist.
            GitError: If the path is not a valid git repository.
        """
        repo_path = self.repos_dir / repo_name
        if not repo_path.exists():
            raise RepositoryNotFoundError(repo_path, repo_name=repo_name)
        try:
            return Repo(repo_path)
        except InvalidGitRepositoryError as e:
            raise GitError(
                f"Not a git repository: {repo_path}",
                suggestion=(
                    "Initialize git in this directory with `git init` "
                    "or clone it with `gitweave setup`."
                ),
                repo_name=repo_name,
            ) from e

    def clone_repo(
        self,
        url: str,
        repo_name: str,
        branch: str | None = None,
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
        target_path = self.repos_dir / repo_name

        if target_path.exists():
            raise FileExistsError(f"Repository directory already exists: {target_path}")

        # Ensure repos directory exists
        self.repos_dir.mkdir(parents=True, exist_ok=True)

        try:
            logger.info("Cloning %s to %s", url, target_path)
            if branch:
                Repo.clone_from(url, target_path, branch=branch)
            else:
                Repo.clone_from(url, target_path)
            logger.info("Successfully cloned %s", repo_name)
            return target_path

        except GitCommandError as e:
            # Clean up partial clone if it exists
            if target_path.exists():
                shutil.rmtree(target_path)
            raise CloneError(url, str(e)) from e

    def get_status(self, repo_name: str) -> GitStatus:
        """Get status for a repository.

        Args:
            repo_name: Name of the repository.

        Returns:
            GitStatus object with all status information.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
            InvalidGitRepositoryError: If the path is not a valid git repository.
        """
        repo = self.get_repo(repo_name)

        # Get current branch
        try:
            current_branch = repo.active_branch.name
        except TypeError:
            # Detached HEAD state
            current_branch = str(repo.head.commit)[:8]

        # Check if dirty (any uncommitted changes)
        is_dirty = repo.is_dirty(untracked_files=True)

        # Get untracked files
        untracked_files = list(repo.untracked_files)

        # Get modified (unstaged) files
        modified_files: list[str] = []
        if repo.head.is_valid():
            for diff in repo.index.diff(None):
                if diff.a_path:
                    modified_files.append(diff.a_path)

        # Get staged files
        staged_files: list[str] = []
        if repo.head.is_valid():
            for diff in repo.index.diff("HEAD"):
                if diff.a_path:
                    staged_files.append(diff.a_path)

        # Check remote and calculate ahead/behind
        has_remote = len(repo.remotes) > 0
        ahead = 0
        behind = 0

        if has_remote:
            try:  # noqa: SIM105
                ahead, behind = self._calculate_ahead_behind(repo)
            except (GitCommandError, ValueError, KeyError):
                # Can't calculate ahead/behind (no tracking branch, etc.)
                pass

        return GitStatus(
            repo_name=repo_name,
            current_branch=current_branch,
            is_dirty=is_dirty,
            untracked_files=untracked_files,
            modified_files=modified_files,
            staged_files=staged_files,
            ahead=ahead,
            behind=behind,
            has_remote=has_remote,
        )

    def _calculate_ahead_behind(self, repo: Repo) -> tuple[int, int]:
        """Calculate commits ahead and behind for the active branch.

        Args:
            repo: GitPython Repo object.

        Returns:
            Tuple of (ahead, behind) commit counts.
        """
        try:
            # Get tracking branch
            tracking_branch = repo.active_branch.tracking_branch()
            if tracking_branch is None:
                return 0, 0

            local_commit: Commit = repo.head.commit
            remote_commit: Commit = tracking_branch.commit

            # Find merge base
            merge_base = repo.merge_base(local_commit, remote_commit)
            if not merge_base:
                return 0, 0

            base_commit: Commit = merge_base[0]

            # Count commits
            ahead = sum(1 for _ in repo.iter_commits(f"{base_commit}..{local_commit}"))
            behind = sum(1 for _ in repo.iter_commits(f"{base_commit}..{remote_commit}"))

            return ahead, behind

        except (GitCommandError, ValueError, TypeError, AttributeError):
            return 0, 0

    def get_current_branch(self, repo_name: str) -> str:
        """Get the current branch name for a repository.

        Args:
            repo_name: Name of the repository.

        Returns:
            Name of the current branch, or commit hash if detached HEAD.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
        """
        repo = self.get_repo(repo_name)
        try:
            return repo.active_branch.name
        except TypeError:
            # Detached HEAD state
            return str(repo.head.commit)[:8]

    def has_uncommitted_changes(self, repo_name: str) -> bool:
        """Check if a repository has uncommitted changes.

        Checks for staged changes, unstaged modifications, and untracked files.

        Args:
            repo_name: Name of the repository.

        Returns:
            True if there are uncommitted changes.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
        """
        repo = self.get_repo(repo_name)
        return repo.is_dirty(untracked_files=True)

    def _workspace_repo_names(self) -> list[str]:
        """Names of the repos to scan: those in the registry that exist on disk.

        A folder in repos/ that the registry does not list (a stray clone, a
        scratch checkout) is not part of the workspace and is left out. With
        no registry file at all, every folder in repos/ counts.

        Raises:
            ConfigurationError: If the registry exists but cannot be parsed.
        """
        if not self.repos_dir.exists():
            return []
        registry = self.workspace_root / ".workspace" / "registry.yaml"
        if not registry.exists():
            return [path.name for path in self.repos_dir.iterdir() if path.is_dir()]
        names = ConfigManager(self.workspace_root).load_registry().repo_names
        return [name for name in names if (self.repos_dir / name).is_dir()]

    def get_modified_repos(self) -> list[str]:
        """Get list of repositories with uncommitted changes.

        Looks at the repos listed in the workspace registry (see
        ``_workspace_repo_names``) and returns those with uncommitted changes.

        Returns:
            List of repository names with uncommitted changes.
        """
        modified_repos: list[str] = []

        for repo_name in self._workspace_repo_names():
            try:
                if self.has_uncommitted_changes(repo_name):
                    modified_repos.append(repo_name)
            except (RepositoryNotFoundError, InvalidGitRepositoryError):
                # Skip non-git directories
                continue
            except Exception as e:
                logger.warning("Error checking repo %s: %s", repo_name, e)
                continue

        return sorted(modified_repos)

    def get_unpushed_repos(self, remote: str | None = None) -> list[str]:
        """Get repositories whose current branch has commits not on a remote.

        A repo counts as unpushed when HEAD has at least one commit that no
        remote-tracking ref contains. That covers a new branch with commits, a
        branch ahead of its upstream, and a branch whose remote copy was
        deleted. Two cases are not counted: a new branch with no commits of its
        own, and a branch whose remote copy was deleted after its work landed
        on the remote's default branch (for example a squash-merged PR).
        Detached HEADs, repos without remotes and folders the registry does
        not list are skipped.

        Args:
            remote: Only look at this remote's branches. Defaults to all remotes.

        Returns:
            Sorted list of repository names with unpushed commits.
        """
        unpushed: list[str] = []
        remotes_arg = f"--remotes={remote}" if remote else "--remotes"
        for repo_name in self._workspace_repo_names():
            try:
                repo = self.get_repo(repo_name)
                if repo.head.is_detached or not repo.remotes:
                    continue
                if remote and remote not in [r.name for r in repo.remotes]:
                    continue
                new_commits = int(repo.git.rev_list("--count", "HEAD", "--not", remotes_arg))
                if new_commits > 0 and not self._landed_after_upstream_deleted(
                    repo_name, repo, remote
                ):
                    unpushed.append(repo_name)
            except (RepositoryNotFoundError, InvalidGitRepositoryError):
                continue
            except Exception as e:
                logger.warning("Error checking repo %s: %s", repo_name, e)
                continue

        return sorted(unpushed)

    def _landed_after_upstream_deleted(
        self, repo_name: str, repo: Repo, only_remote: str | None = None
    ) -> bool:
        """Whether the branch's upstream is gone and all its work is on the default branch.

        With ``only_remote``, this is False unless the upstream is on that remote.
        """
        branch = repo.active_branch
        tracking = branch.tracking_branch()
        if tracking is None or tracking.is_valid():
            return False
        remote = tracking.remote_name
        if only_remote and remote != only_remote:
            return False
        try:
            head = str(repo.git.symbolic_ref(f"refs/remotes/{remote}/HEAD"))
            default = head.removeprefix(f"refs/remotes/{remote}/")
        except GitCommandError:
            default = "main"
        try:
            base_ref = f"{remote}/{default}"
            if base_ref not in [ref.name for ref in repo.refs]:
                return False
            return not self.changed_files_not_in_base(repo_name, base_ref)
        except GitCommandError:
            return False

    def create_branch(
        self,
        repo_name: str,
        branch_name: str,
        from_branch: str | None = None,
    ) -> None:
        """Create and checkout a new branch.

        Args:
            repo_name: Name of the repository.
            branch_name: Name of the new branch to create.
            from_branch: Optional base branch. Defaults to current branch.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
            GitCommandError: If branch creation fails.
        """
        repo = self.get_repo(repo_name)

        try:
            # Determine the starting point
            if from_branch:
                if from_branch in repo.heads:
                    start_point = repo.heads[from_branch]
                elif from_branch in [ref.name for ref in repo.remote().refs]:
                    # Try remote branch
                    start_point = repo.remote().refs[from_branch]
                else:
                    raise BranchNotFoundError(repo_name, from_branch)
            elif not repo.head.is_valid():
                raise GitError(
                    "has no commits yet, so there is nothing to branch from",
                    suggestion="Make a first commit in it, or leave it out with --repos.",
                    repo_name=repo_name,
                )
            else:
                start_point = repo.head.commit

            # Create and checkout the new branch
            new_branch = repo.create_head(branch_name, start_point)
            new_branch.checkout()
            logger.info("Created and checked out branch '%s' in %s", branch_name, repo_name)

        except GitCommandError as e:
            raise GitError(
                f"Failed to create branch '{branch_name}': {e}",
                suggestion=(
                    f"Check if a branch named '{branch_name}' already exists with `git branch -a`."
                ),
                repo_name=repo_name,
            ) from e

    def checkout_branch(self, repo_name: str, branch_name: str) -> None:
        """Checkout an existing branch.

        Args:
            repo_name: Name of the repository.
            branch_name: Name of the branch to checkout.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
            BranchNotFoundError: If the branch doesn't exist.
        """
        repo = self.get_repo(repo_name)

        # Check local branches first
        if branch_name in repo.heads:
            repo.heads[branch_name].checkout()
            logger.info("Checked out branch '%s' in %s", branch_name, repo_name)
            return

        # Try to checkout remote tracking branch
        for remote in repo.remotes:
            remote_ref = f"{remote.name}/{branch_name}"
            try:
                # Fetch first to ensure we have the latest
                remote.fetch(branch_name)
                # Create local branch tracking remote
                repo.create_head(branch_name, remote_ref)
                repo.heads[branch_name].set_tracking_branch(repo.refs[remote_ref])
                repo.heads[branch_name].checkout()
                logger.info(
                    "Checked out remote branch '%s' in %s (tracking %s)",
                    branch_name,
                    repo_name,
                    remote_ref,
                )
                return
            except GitCommandError:
                continue

        raise BranchNotFoundError(repo_name, branch_name)

    def pull_skip_reason(self, repo_name: str) -> str | None:
        """Why a pull of the current branch cannot work, if it cannot.

        Call it after a fetch, so a branch deleted on the remote shows as gone.

        Args:
            repo_name: Name of the repository.

        Returns:
            A short reason (detached HEAD, never pushed, upstream gone), or None
            when the branch has an upstream to pull from.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
        """
        repo = self.get_repo(repo_name)
        if repo.head.is_detached:
            return "detached HEAD, no branch to pull into"
        branch = repo.active_branch
        tracking = branch.tracking_branch()
        if tracking is None:
            return f"branch '{branch.name}' was never pushed"
        if not tracking.is_valid():
            return f"upstream '{tracking.name}' no longer exists on the remote"
        return None

    def pull(self, repo_name: str, remote: str = "origin") -> None:
        """Pull latest changes from remote.

        Uses exponential backoff to retry transient network failures when
        communicating with the remote repository.

        Args:
            repo_name: Name of the repository.
            remote: Name of the remote. Defaults to "origin".

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
            RemoteOperationError: If the pull fails after all retry attempts.
        """
        repo = self.get_repo(repo_name)

        try:
            repo.remote(remote)
        except ValueError as e:
            raise RemoteOperationError("pull", repo_name, f"Remote '{remote}' not found") from e

        logger.info("Pulling from %s in %s", remote, repo_name)
        self._run_remote_command(repo, "pull", repo_name, remote)
        logger.info("Successfully pulled from %s", remote)

    def _run_remote_command(
        self, repo: Repo, command: str, repo_name: str, remote: str, *options: str
    ) -> None:
        """Run ``git <command> [options] <remote>``, retrying only when the remote was unreachable.

        Raises:
            RemoteOperationError: With git's own message, once git refuses or the
                retries run out.
        """

        @retry_on_network_error(
            max_attempts=3, delay=1.0, backoff=2.0, exceptions=(_TransientGitError,)
        )
        def attempt() -> None:
            try:
                getattr(repo.git, command)(*options, remote)
            except GitCommandError as e:
                if _is_network_failure(git_message(e)):
                    raise _TransientGitError(e) from e
                raise

        try:
            attempt()
        except _TransientGitError as e:
            raise RemoteOperationError(command, repo_name, e.message) from e
        except GitCommandError as e:
            raise RemoteOperationError(command, repo_name, git_message(e)) from e

    def push(
        self,
        repo_name: str,
        remote: str = "origin",
        set_upstream: bool = False,
    ) -> None:
        """Push changes to remote.

        Retries only when the remote could not be reached; a push git refuses
        (wrong upstream, rejected, no access) fails at once with git's full
        message, hints included.

        Args:
            repo_name: Name of the repository.
            remote: Name of the remote. Defaults to "origin".
            set_upstream: Whether to set upstream tracking. Defaults to False.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
            RemoteOperationError: If git refuses the push, or the remote stays
                unreachable after all retry attempts.
        """
        repo = self.get_repo(repo_name)

        if repo.head.is_detached:
            raise RemoteOperationError(
                "push", repo_name, "HEAD is detached: check out a branch to push"
            )
        try:
            remote_obj: Remote = repo.remote(remote)
            current_branch = repo.active_branch.name
        except ValueError as e:
            raise RemoteOperationError("push", repo_name, f"Remote '{remote}' not found") from e

        # A branch that was never pushed has no upstream; plain `git push` would
        # fail, so set it up the way `push.autoSetupRemote` does.
        if not set_upstream and repo.active_branch.tracking_branch() is None:
            set_upstream = True

        @retry_on_network_error(
            max_attempts=3, delay=1.0, backoff=2.0, exceptions=(_TransientGitError,)
        )
        def attempt() -> PushInfoList:
            logger.info("Pushing to %s in %s", remote, repo_name)
            stderr = _StderrRecorder()
            try:
                if set_upstream:
                    return remote_obj.push(
                        refspec=f"{current_branch}:{current_branch}",
                        set_upstream=True,
                        progress=stderr,
                    )
                return remote_obj.push(progress=stderr)
            except GitCommandError as e:
                message = stderr.message or git_message(e)
                if _is_network_failure(message):
                    raise _TransientGitError(e, message) from e
                raise RemoteOperationError("push", repo_name, message) from e

        try:
            results = attempt()
        except _TransientGitError as e:
            raise RemoteOperationError("push", repo_name, e.message) from e

        # GitPython only logs some failures (e.g. a rejected non-fast-forward)
        failed = PushInfo.ERROR | PushInfo.REJECTED | PushInfo.REMOTE_REJECTED
        failed |= PushInfo.REMOTE_FAILURE
        problems = [info.summary.strip() for info in results if info.flags & failed]
        if problems or not results:
            reason = "; ".join(problems) or "git push reported no updated refs"
            if "fetch first" in reason:
                reason += " (the remote has new commits: pull first)"
            elif "non-fast-forward" in reason:
                reason += self._non_fast_forward_hint(repo, remote, current_branch)
            raise RemoteOperationError("push", repo_name, reason)
        logger.info("Successfully pushed to %s", remote)

    @staticmethod
    def _non_fast_forward_hint(repo: Repo, remote: str, branch: str) -> str:
        """Advice for a non-fast-forward push: behind, or diverged."""
        try:
            ahead = int(repo.git.rev_list("--count", f"{remote}/{branch}..HEAD"))
        except GitCommandError:
            ahead = 1
        if ahead == 0:
            return (
                " (the remote has commits you don't: pull, or force-push if you"
                " removed them on purpose)"
            )
        return " (the branches have diverged: pull, or force-push if you rewrote history)"

    def fetch(self, repo_name: str, remote: str = "origin", *, prune: bool = False) -> None:
        """Fetch updates from remote without merging.

        Uses exponential backoff to retry transient network failures when
        communicating with the remote repository.

        Args:
            repo_name: Name of the repository.
            remote: Name of the remote. Defaults to "origin".
            prune: Run ``git fetch --prune``: drop this remote's remote-tracking
                refs whose branch was deleted on the remote, so a branch whose
                upstream is gone shows as gone. Tags and other remotes are kept.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
            RemoteOperationError: If the fetch fails after all retry attempts.
        """
        repo = self.get_repo(repo_name)

        try:
            repo.remote(remote)
        except ValueError as e:
            raise RemoteOperationError("fetch", repo_name, f"Remote '{remote}' not found") from e

        logger.info("Fetching from %s in %s", remote, repo_name)
        options = ("--prune",) if prune else ()
        self._run_remote_command(repo, "fetch", repo_name, remote, *options)
        logger.info("Successfully fetched from %s", remote)

    def get_diff_summary(self, repo_name: str, staged_only: bool = False) -> DiffSummary:
        """Get summary of changes in a repository.

        Args:
            repo_name: Name of the repository.
            staged_only: If True, only include staged changes. Defaults to False.

        Returns:
            DiffSummary with change statistics.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
        """
        repo = self.get_repo(repo_name)

        files: list[str] = []
        insertions = 0
        deletions = 0

        if not repo.head.is_valid():
            return DiffSummary(
                repo_name=repo_name,
                files_changed=0,
                insertions=0,
                deletions=0,
                files=[],
            )

        if staged_only:
            # Get staged changes (diff between index and HEAD)
            diffs: list[Diff] = list(repo.index.diff("HEAD", create_patch=True))
        else:
            # Get all changes (staged + unstaged)
            # Combine both staged and unstaged diffs to count all stats
            staged_diffs = repo.index.diff("HEAD", create_patch=True)
            unstaged_diffs = repo.index.diff(None, create_patch=True)
            diffs = list(staged_diffs) + list(unstaged_diffs)

        # Track unique files
        seen_files: set[str] = set()

        # Process diffs
        for diff in diffs:
            # Get file path (a_path for modifications/deletions, b_path for new files)
            file_path = diff.a_path or diff.b_path

            if file_path and file_path not in seen_files:
                files.append(file_path)
                seen_files.add(file_path)

            # Count line statistics from all diffs
            try:
                if diff.diff:
                    diff_data = diff.diff
                    if isinstance(diff_data, bytes):
                        diff_text = diff_data.decode("utf-8", errors="ignore")
                    else:
                        diff_text = diff_data
                    for line in diff_text.splitlines():
                        if line.startswith("+") and not line.startswith("+++"):
                            insertions += 1
                        elif line.startswith("-") and not line.startswith("---"):
                            deletions += 1
            except (AttributeError, UnicodeDecodeError):
                pass

        return DiffSummary(
            repo_name=repo_name,
            files_changed=len(files),
            insertions=insertions,
            deletions=deletions,
            files=files,
        )

    def get_remote_url(self, repo_name: str, remote: str = "origin") -> str | None:
        """Get the URL of a remote.

        Args:
            repo_name: Name of the repository.
            remote: Name of the remote. Defaults to "origin".

        Returns:
            Remote URL, or None if the remote doesn't exist.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
        """
        repo = self.get_repo(repo_name)

        try:
            remote_obj = repo.remote(remote)
            return remote_obj.url
        except ValueError:
            return None

    def get_head_sha(self, repo_name: str) -> str:
        """Full SHA of the current HEAD commit.

        Args:
            repo_name: Name of the repository.

        Returns:
            The 40-character commit SHA.
        """
        return str(self.get_repo(repo_name).head.commit.hexsha)

    def resolve_base_ref(self, repo_name: str, base: str, remote: str = "origin") -> str:
        """Fetch the base branch and return the most up-to-date ref for it.

        Prefers ``<remote>/<base>`` so comparisons see work merged on the
        server (for example by a squash merge) that the local branch lacks.

        Args:
            repo_name: Name of the repository.
            base: Base branch name, e.g. "main".
            remote: Remote name. Defaults to "origin".

        Returns:
            ``"<remote>/<base>"`` if it exists after fetching, else ``base``.

        Raises:
            BranchNotFoundError: If neither ``<remote>/<base>`` nor ``base`` exists.
        """
        repo = self.get_repo(repo_name)
        with contextlib.suppress(ValueError, GitCommandError):
            repo.remote(remote).fetch(base)
        ref_names = {ref.name for ref in repo.refs}
        remote_ref = f"{remote}/{base}"
        if remote_ref in ref_names:
            return remote_ref
        if base in ref_names:
            return base
        raise BranchNotFoundError(repo_name, base)

    def changed_files_not_in_base(self, repo_name: str, base_ref: str) -> list[str]:
        """Files the branch touched whose branch version differs from ``base_ref``.

        A file counts as landed only when the branch's version (content, mode
        and type) is identical to the base's. That can't hide real work: if
        every file the branch's commits touched matches the base, merging the
        branch would change nothing. So it works after a merge, a rebase or a
        squash merge, and catches later commits that undo landed work.

        The cost of being exact: a touched file the base also changed (after
        the branch's work landed, or on its own while the branch's net change
        to it was nil) reads as not landed. ``pr create`` checks GitHub's
        merged PRs first, which covers the landed case.

        Args:
            repo_name: Name of the repository.
            base_ref: Ref to compare against, e.g. "origin/main".

        Returns:
            Sorted list of paths whose branch version is not on ``base_ref``.
        """
        repo = self.get_repo(repo_name)
        if not repo.merge_base(base_ref, "HEAD"):
            return sorted(repo.git.ls_files().splitlines())
        _, unlanded = self._touched_and_unlanded(repo, base_ref, "HEAD")
        return sorted(unlanded)

    def commits_not_in_base(self, repo_name: str, base_ref: str) -> list[str]:
        """One-line summaries of branch commits whose work is not on ``base_ref``.

        Finds the newest branch commit whose version of every file touched up
        to it is identical on ``base_ref`` (for example the last commit before
        a squash merge). Only commits after that point are returned.

        Args:
            repo_name: Name of the repository.
            base_ref: Ref to compare against, e.g. "origin/main".

        Returns:
            ``"<short sha> <subject>"`` lines, newest first.
        """
        repo = self.get_repo(repo_name)
        merge_base = repo.merge_base(base_ref, "HEAD")
        if not merge_base:
            return str(repo.git.log("--format=%h %s", "HEAD")).splitlines()
        landed = self._last_landed(repo, base_ref, merge_base[0].hexsha)
        # Leave out commits the branch got by merging the base in
        return str(
            repo.git.log("--format=%h %s", f"{landed}..HEAD", f"^{base_ref}", "--")
        ).splitlines()

    def pending_diff_start(self, repo_name: str, base_ref: str) -> str:
        """Commit to diff ``HEAD`` against to show only work not on ``base_ref``.

        The newest branch commit whose work is all on the base, if it comes
        after the fork point; otherwise the fork point, as a GitHub PR shows
        it. Diffing from there leaves out squash-merged lines, and changes the
        branch got by merging the base in.

        Args:
            repo_name: Name of the repository.
            base_ref: Ref to compare against, e.g. "origin/main".

        Returns:
            A commit sha. The fork point is ``HEAD``'s merge base with ``base_ref``.

        Raises:
            GitCommandError: If ``HEAD`` shares no history with ``base_ref``.
        """
        repo = self.get_repo(repo_name)
        fork = repo.merge_base(base_ref, "HEAD")[0].hexsha
        landed = self._last_landed(repo, base_ref, fork)
        return landed if repo.is_ancestor(repo.commit(fork), repo.commit(landed)) else fork

    def _last_landed(self, repo: Repo, base_ref: str, fork: str) -> str:
        """Newest commit in ``fork..HEAD`` whose work is all on ``base_ref``, else ``fork``."""
        for sha in self._paths_by_commit(repo, fork, "HEAD"):  # newest first
            touched, unlanded = self._touched_and_unlanded(repo, base_ref, sha)
            if touched and not unlanded:
                return sha
        return fork

    def _touched_and_unlanded(
        self, repo: Repo, base_ref: str, tip: str
    ) -> tuple[set[str], set[str]]:
        """Paths the branch up to ``tip`` touched, and those not identical on the base.

        Touched means changed by a branch commit, or different from the fork
        point at ``tip``. The second part catches what merges did: a merge that
        keeps the branch's old copy of a file the base changed. Files a clean
        merge of the base brought in are the same at the fork point, so they
        don't count.
        """
        fork = repo.merge_base(base_ref, tip)[0].hexsha
        touched = set().union(*self._paths_by_commit(repo, fork, tip).values())
        touched |= self._paths_differing(repo, fork, tip)
        return touched, touched & self._paths_differing(repo, base_ref, tip)

    @staticmethod
    def _paths_by_commit(repo: Repo, fork: str, tip: str) -> dict[str, set[str]]:
        """Paths each non-merge commit in ``fork..tip`` touched, newest first.

        Merge commits are listed with no paths: what they changed shows up in
        the diff from the fork point instead.
        """
        out = str(
            repo.git.log(
                "--format=%x00%H", "--name-only", "--no-renames", "-z", f"{fork}..{tip}", "--"
            )
        )
        # Records look like "\0<sha>\0\n<path>\0<path>\0", one per commit
        result: dict[str, set[str]] = {}
        for record in out.split("\0\0"):
            sha, *paths = record.lstrip("\0").split("\0")
            if not sha:
                continue
            if paths:
                paths[0] = paths[0].removeprefix("\n")
            result.setdefault(sha, set()).update(path for path in paths if path)
        return result

    @staticmethod
    def _paths_differing(repo: Repo, a: str, b: str) -> set[str]:
        """Paths whose entry (content, mode or type) differs between two commits."""
        out = str(repo.git.diff("--name-only", "--no-renames", "-z", a, b, "--"))
        return {path for path in out.split("\0") if path}

    def has_unmerged_changes(self, repo_name: str, base: str, remote: str = "origin") -> bool:
        """Whether the current branch has work that is not on the base branch yet.

        Args:
            repo_name: Name of the repository.
            base: Base branch name, e.g. "main".
            remote: Remote name. Defaults to "origin".

        Returns:
            False if every change on the branch is already on the base branch.
        """
        base_ref = self.resolve_base_ref(repo_name, base, remote)
        return bool(self.changed_files_not_in_base(repo_name, base_ref))

    def has_remote_branch(
        self,
        repo_name: str,
        branch_name: str,
        remote: str = "origin",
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
        repo = self.get_repo(repo_name)

        try:
            remote_obj = repo.remote(remote)
            # Fetch to ensure we have latest refs
            remote_obj.fetch()

            remote_ref = f"{remote}/{branch_name}"
            return remote_ref in [ref.name for ref in repo.refs]

        except (ValueError, GitCommandError):
            return False

    def list_branches(self, repo_name: str, include_remote: bool = False) -> list[str]:
        """List all branches in a repository.

        Args:
            repo_name: Name of the repository.
            include_remote: Whether to include remote tracking branches.

        Returns:
            List of branch names.

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.
        """
        repo = self.get_repo(repo_name)

        branches = [head.name for head in repo.heads]

        if include_remote:
            for remote in repo.remotes:
                for ref in remote.refs:
                    # Skip HEAD reference
                    if ref.name.endswith("/HEAD"):
                        continue
                    branches.append(ref.name)

        return sorted(branches)

    def get_commit_log(
        self,
        repo_name: RepoName,
        max_count: int = 10,
        branch: BranchName | None = None,
    ) -> list[CommitLogEntry]:
        """Get recent commit log entries.

        Args:
            repo_name: Name of the repository.
            max_count: Maximum number of commits to return. Defaults to 10.
            branch: Optional branch name. Defaults to current branch (HEAD).

        Returns:
            List of commit entries. Each entry is a TypedDict with:
            - hash: Short commit hash (8 characters)
            - author: Commit author name
            - date: ISO 8601 formatted commit date
            - message: First line of the commit message

        Raises:
            RepositoryNotFoundError: If the repository doesn't exist.

        Example:
            >>> commits = git_ops.get_commit_log("my-repo", max_count=5)
            >>> for commit in commits:
            ...     print(f"{commit['hash']}: {commit['message']}")
        """
        repo = self.get_repo(repo_name)

        commits: list[CommitLogEntry] = []

        try:
            revision = branch if branch else "HEAD"
            for commit in repo.iter_commits(revision, max_count=max_count):
                commits.append(
                    CommitLogEntry(
                        hash=str(commit.hexsha)[:8],
                        author=str(commit.author),
                        date=commit.committed_datetime.isoformat(),
                        message=str(commit.message).strip().split("\n")[0],
                    )
                )
        except GitCommandError:
            pass

        return commits


__all__ = [
    "DiffSummary",
    "GitOperations",
    "GitStatus",
    "find_real_git",
    "get_real_git",
]
