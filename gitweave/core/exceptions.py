"""Custom exception hierarchy for GitWeave.

This module provides an exception hierarchy for the gitweave CLI tool.
All exceptions include helpful suggestions for recovery, improving the user
experience when errors occur.

Example:
    >>> from gitweave.core.exceptions import WorkspaceError
    >>>
    >>> raise WorkspaceError(
    ...     "Workspace not initialized",
    ...     suggestion="Run `gitweave setup` to create workspace structure"
    ... )

The exception hierarchy is:
    GitWeaveError (base)
    ├── WorkspaceError - workspace structure/state issues
    ├── ConfigError - configuration file issues
    │   └── CircularDependencyError - circular deps in config
    ├── GitError - git operation failures
    │   ├── RepositoryNotFoundError - repo path not found
    │   ├── BranchNotFoundError - branch doesn't exist
    │   ├── CloneError - cloning failed
    │   ├── RemoteOperationError - push/pull/fetch failed
    │   └── GitBinaryNotFoundError - real git binary not found
    ├── GitHubError - GitHub API/CLI issues
    │   ├── GitHubAuthError - authentication failed
    │   ├── GitHubCLINotFoundError - gh CLI not installed
    │   └── PRCreationError - PR creation failed
    ├── DependencyError - repository dependency issues
    └── ValidationError - validation check failures
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence


class GitWeaveError(Exception):
    """Base exception for all gitweave errors.

    All gitweave exceptions inherit from this class. It provides:
    - A human-readable error message
    - An optional suggestion for how to resolve the error
    - A custom __str__ that formats both message and suggestion

    Attributes:
        message: The primary error message describing what went wrong.
        suggestion: Optional recovery suggestion for the user.

    Example:
        >>> try:
        ...     raise GitWeaveError("Something went wrong", suggestion="Try this instead")
        ... except GitWeaveError as e:
        ...     print(str(e))
        Something went wrong

        Suggestion: Try this instead
    """

    def __init__(
        self,
        message: str,
        suggestion: str | None = None,
    ) -> None:
        """Initialize the exception.

        Args:
            message: The primary error message.
            suggestion: Optional suggestion for recovery.
        """
        self.message = message
        self.suggestion = suggestion
        super().__init__(message)

    def __str__(self) -> str:
        """Format error message with suggestion if available.

        Returns:
            Formatted error string, optionally including suggestion.
        """
        if self.suggestion:
            return f"{self.message}\n\n💡 Suggestion: {self.suggestion}"
        return self.message

    def __repr__(self) -> str:
        """Return a detailed representation for debugging.

        Returns:
            String representation with class name and attributes.
        """
        return (
            f"{self.__class__.__name__}(message={self.message!r}, suggestion={self.suggestion!r})"
        )


# =============================================================================
# Workspace Errors
# =============================================================================


class WorkspaceError(GitWeaveError):
    """Errors related to workspace structure or state.

    Raised when there are issues with the workspace directory structure,
    missing components, or invalid workspace state.

    Example:
        >>> raise WorkspaceError(
        ...     "Workspace not initialized",
        ...     suggestion="Run `gitweave setup` to create workspace structure"
        ... )
    """


class WorkspaceNotFoundError(WorkspaceError):
    """Raised when no workspace root can be found.

    This error occurs when searching upward from the current directory
    fails to find a `.workspace` directory.

    Attributes:
        search_start: The path where the search began.
    """

    def __init__(
        self,
        search_start: Path,
        suggestion: str | None = None,
    ) -> None:
        """Initialize with the starting search path.

        Args:
            search_start: The path where the search began.
            suggestion: Optional custom suggestion.
        """
        self.search_start = search_start
        default_suggestion = (
            "Run `gitweave setup` to create a new workspace, "
            "or navigate to an existing workspace directory."
        )
        super().__init__(
            f"Could not find workspace root (.workspace directory) starting from: {search_start}",
            suggestion=suggestion or default_suggestion,
        )


# =============================================================================
# Configuration Errors
# =============================================================================


class ConfigError(GitWeaveError):
    """Errors related to configuration files.

    Raised when there are issues loading, parsing, or validating
    configuration files such as registry.yaml.

    Attributes:
        config_path: Optional path to the configuration file with the error.
        field: Optional name of the specific field that caused the error.

    Example:
        >>> raise ConfigError(
        ...     "Invalid YAML syntax in registry.yaml",
        ...     suggestion="Check your YAML formatting at line 42"
        ... )
    """

    def __init__(
        self,
        message: str,
        suggestion: str | None = None,
        config_path: Path | None = None,
        field: str | None = None,
    ) -> None:
        """Initialize configuration error.

        Args:
            message: The error message.
            suggestion: Optional recovery suggestion.
            config_path: Path to the problematic config file.
            field: Name of the specific field that caused the error.
        """
        self.config_path = config_path
        self.field = field

        # Build full message
        full_message = message
        if field:
            full_message = f"Invalid configuration for '{field}': {message}"
        if config_path:
            full_message = f"{full_message} (in {config_path})"

        default_suggestion = "Check your .workspace/registry.yaml configuration."
        super().__init__(full_message, suggestion=suggestion or default_suggestion)


class RegistryNotFoundError(ConfigError):
    """Raised when the registry.yaml file cannot be found.

    Attributes:
        path: The path where registry.yaml was expected.
    """

    def __init__(
        self,
        path: Path,
        suggestion: str | None = None,
    ) -> None:
        """Initialize with the expected path.

        Args:
            path: The path where registry.yaml was expected.
            suggestion: Optional custom suggestion.
        """
        self.path = path
        default_suggestion = (
            "Ensure you are in a gitweave workspace directory with a .workspace folder. "
            "Run `gitweave setup` to create a new workspace."
        )
        super().__init__(
            f"Registry not found: {path}",
            suggestion=suggestion or default_suggestion,
            config_path=path,
        )


class InvalidConfigError(ConfigError):
    """Raised when configuration data is invalid.

    This is a more specific variant of ConfigError for validation failures.
    """


class CircularDependencyError(ConfigError):
    """Raised when a circular dependency is detected in repository configuration.

    Attributes:
        cycle: List of repository names forming the cycle.
    """

    def __init__(
        self,
        cycle: list[str],
        suggestion: str | None = None,
    ) -> None:
        """Initialize with the cycle path.

        Args:
            cycle: List of repository names forming the cycle.
            suggestion: Optional custom suggestion.
        """
        self.cycle = cycle
        cycle_str = " -> ".join(cycle)
        default_suggestion = (
            "Review the depends_on configuration in .workspace/registry.yaml "
            "and remove the circular reference."
        )
        super().__init__(
            f"Circular dependency detected: {cycle_str}",
            suggestion=suggestion or default_suggestion,
        )


# =============================================================================
# Git Errors
# =============================================================================


class GitError(GitWeaveError):
    """Errors related to git operations.

    Base class for all git-related errors including repository operations,
    branch management, and remote communication.

    Attributes:
        repo_name: Optional name of the repository where the error occurred.

    Example:
        >>> raise GitError(
        ...     "Failed to commit changes",
        ...     suggestion="Ensure you have staged files with `git add`",
        ...     repo_name="ml-models"
        ... )
    """

    def __init__(
        self,
        message: str,
        suggestion: str | None = None,
        repo_name: str | None = None,
    ) -> None:
        """Initialize git error.

        Args:
            message: The error message.
            suggestion: Optional recovery suggestion.
            repo_name: Name of the repository where error occurred.
        """
        self.repo_name = repo_name

        full_message = message
        if repo_name:
            full_message = f"[{repo_name}] {message}"

        super().__init__(full_message, suggestion=suggestion)


class RepositoryNotFoundError(GitError):
    """Raised when a repository is not found at the expected path.

    Attributes:
        path: The path where the repository was expected.
    """

    def __init__(
        self,
        path: Path,
        repo_name: str | None = None,
        suggestion: str | None = None,
    ) -> None:
        """Initialize with the path that was not found.

        Args:
            path: The path where the repository was expected.
            repo_name: Optional repository name.
            suggestion: Optional custom suggestion.
        """
        self.path = path
        default_suggestion = "Clone the repository with `gitweave setup` or check that the path exists."
        super().__init__(
            f"Repository not found: {path}",
            suggestion=suggestion or default_suggestion,
            repo_name=repo_name,
        )


class BranchNotFoundError(GitError):
    """Raised when a branch is not found in a repository.

    Attributes:
        branch_name: The branch that was not found.
    """

    def __init__(
        self,
        repo_name: str,
        branch_name: str,
        suggestion: str | None = None,
    ) -> None:
        """Initialize with repository and branch names.

        Args:
            repo_name: The repository name.
            branch_name: The branch that was not found.
            suggestion: Optional custom suggestion.
        """
        self.branch_name = branch_name
        default_suggestion = (
            f"Create the branch with `git checkout -b {branch_name}` or "
            f"`gitweave branch {branch_name}`. "
            "Use `git branch -a` to list available branches."
        )
        super().__init__(
            f"Branch '{branch_name}' not found",
            suggestion=suggestion or default_suggestion,
            repo_name=repo_name,
        )


class CloneError(GitError):
    """Raised when repository cloning fails.

    Attributes:
        url: The URL that failed to clone.
    """

    def __init__(
        self,
        url: str,
        reason: str,
        suggestion: str | None = None,
    ) -> None:
        """Initialize with clone details.

        Args:
            url: The URL that failed to clone.
            reason: Detailed error message from git.
            suggestion: Optional custom suggestion.
        """
        self.url = url
        self.reason = reason
        default_suggestion = (
            "Check your network connection and repository access. "
            "Ensure you have SSH keys or tokens configured for authentication. "
            "Verify the URL is correct."
        )
        super().__init__(
            f"Failed to clone '{url}': {reason}",
            suggestion=suggestion or default_suggestion,
        )


class RemoteOperationError(GitError):
    """Raised when a remote operation (push/pull/fetch) fails.

    Attributes:
        operation: The operation that failed (push, pull, fetch).
    """

    def __init__(
        self,
        operation: str,
        repo_name: str,
        reason: str,
        suggestion: str | None = None,
    ) -> None:
        """Initialize with operation details.

        Args:
            operation: The operation that failed (push, pull, fetch).
            repo_name: The repository name.
            reason: Detailed error message.
            suggestion: Optional custom suggestion.
        """
        self.operation = operation
        self.reason = reason

        # Provide operation-specific suggestions
        if suggestion is None:
            if operation == "push":
                suggestion = (
                    "Ensure you have push access to the remote repository. "
                    "If the branch doesn't exist on remote, use `git push -u origin <branch>`. "
                    "If rejected, try `git pull --rebase` first."
                )
            elif operation == "pull":
                suggestion = (
                    "Ensure you have no uncommitted changes that conflict. "
                    "Try `git stash` before pulling, then `git stash pop` after."
                )
            elif operation == "fetch":
                suggestion = (
                    "Check your network connection and remote configuration. "
                    "Verify the remote exists with `git remote -v`."
                )
            else:
                suggestion = "Check your network connection and repository access."

        super().__init__(
            f"Failed to {operation}: {reason}",
            suggestion=suggestion,
            repo_name=repo_name,
        )


class UncommittedChangesError(GitError):
    """Raised when an operation cannot proceed due to uncommitted changes.

    Attributes:
        files: List of files with uncommitted changes.
    """

    def __init__(
        self,
        repo_name: str,
        files: Sequence[str] | None = None,
        suggestion: str | None = None,
    ) -> None:
        """Initialize with repository and changed files.

        Args:
            repo_name: The repository name.
            files: List of files with uncommitted changes.
            suggestion: Optional custom suggestion.
        """
        self.files = list(files) if files else []

        message = "Repository has uncommitted changes"
        if self.files:
            file_list = ", ".join(self.files[:3])
            if len(self.files) > 3:
                file_list += f", and {len(self.files) - 3} more"
            message = f"{message}: {file_list}"

        default_suggestion = (
            "Commit your changes with `gitweave commit -m 'message' -a`, or stash them with `git stash`."
        )
        super().__init__(
            message,
            suggestion=suggestion or default_suggestion,
            repo_name=repo_name,
        )


class GitBinaryNotFoundError(GitError):
    """Raised when a real git binary cannot be found on PATH.

    This error occurs when gitweave needs to delegate to the real git
    binary but cannot find one, either via the GITWEAVE_GIT_PATH
    environment variable or by searching PATH.
    """

    def __init__(
        self,
        suggestion: str | None = None,
    ) -> None:
        """Initialize git binary not found error.

        Args:
            suggestion: Optional custom suggestion.
        """
        default_suggestion = (
            "Install git from https://git-scm.com/ or ensure it is on your PATH.\n"
            "You can also set the GITWEAVE_GIT_PATH environment variable "
            "to the git binary path."
        )
        super().__init__(
            "Could not find a real git binary on PATH",
            suggestion=suggestion or default_suggestion,
        )


# =============================================================================
# GitHub Errors
# =============================================================================


class GitHubError(GitWeaveError):
    """Errors related to GitHub operations.

    Base class for all GitHub-related errors including authentication,
    API calls, and PR management.

    Attributes:
        repo_name: Optional name of the repository where the error occurred.

    Example:
        >>> raise GitHubError(
        ...     "Failed to create pull request",
        ...     suggestion="Ensure you've run `gh auth login`"
        ... )
    """

    def __init__(
        self,
        message: str,
        suggestion: str | None = None,
        repo_name: str | None = None,
    ) -> None:
        """Initialize GitHub error.

        Args:
            message: The error message.
            suggestion: Optional recovery suggestion.
            repo_name: Name of the repository where error occurred.
        """
        self.repo_name = repo_name

        full_message = message
        if repo_name:
            full_message = f"[{repo_name}] {message}"

        super().__init__(full_message, suggestion=suggestion)


class GitHubAuthError(GitHubError):
    """Raised when GitHub CLI is not authenticated."""

    def __init__(
        self,
        suggestion: str | None = None,
    ) -> None:
        """Initialize authentication error.

        Args:
            suggestion: Optional custom suggestion.
        """
        default_suggestion = (
            "Run `gh auth login` to authenticate with GitHub. "
            "You can use a personal access token or browser-based authentication."
        )
        super().__init__(
            "GitHub CLI is not authenticated",
            suggestion=suggestion or default_suggestion,
        )


class GitHubCLINotFoundError(GitHubError):
    """Raised when GitHub CLI is not installed."""

    def __init__(
        self,
        suggestion: str | None = None,
    ) -> None:
        """Initialize CLI not found error.

        Args:
            suggestion: Optional custom suggestion.
        """
        default_suggestion = (
            "Install the GitHub CLI from https://cli.github.com/. "
            "On macOS: `brew install gh`. "
            "On Ubuntu/Debian: `sudo apt install gh`."
        )
        super().__init__(
            "GitHub CLI (gh) is not installed or not in PATH",
            suggestion=suggestion or default_suggestion,
        )


class PRCreationError(GitHubError):
    """Raised when PR creation fails.

    Attributes:
        reason: Detailed reason for the failure.
    """

    def __init__(
        self,
        repo_name: str,
        reason: str,
        suggestion: str | None = None,
    ) -> None:
        """Initialize PR creation error.

        Args:
            repo_name: The repository name.
            reason: Detailed reason for failure.
            suggestion: Optional custom suggestion.
        """
        self.reason = reason

        # Detect common failure patterns and provide specific suggestions
        if suggestion is None:
            if "already exists" in reason.lower():
                suggestion = (
                    "A PR already exists for this branch. Use `gitweave pr list` to see existing PRs."
                )
            elif "not pushed" in reason.lower() or "upstream" in reason.lower():
                suggestion = (
                    "Push your branch first with `gitweave push -u` or `git push -u origin <branch>`."
                )
            elif "permission" in reason.lower() or "access" in reason.lower():
                suggestion = (
                    "Ensure you have write access to the repository. "
                    "Check your authentication with `gh auth status`."
                )
            else:
                suggestion = (
                    "Ensure your branch is pushed and you have repository access. "
                    "Check `gh auth status` for authentication issues."
                )

        super().__init__(
            f"Failed to create PR: {reason}",
            suggestion=suggestion,
            repo_name=repo_name,
        )


class PRUpdateError(GitHubError):
    """Raised when PR update fails.

    Attributes:
        pr_number: The PR number that failed to update.
    """

    def __init__(
        self,
        repo_name: str,
        pr_number: int,
        reason: str,
        suggestion: str | None = None,
    ) -> None:
        """Initialize PR update error.

        Args:
            repo_name: The repository name.
            pr_number: The PR number.
            reason: Detailed reason for failure.
            suggestion: Optional custom suggestion.
        """
        self.pr_number = pr_number
        self.reason = reason

        default_suggestion = (
            "Ensure you have write access to the PR. "
            "Check that the PR is still open and not merged or closed."
        )
        super().__init__(
            f"Failed to update PR #{pr_number}: {reason}",
            suggestion=suggestion or default_suggestion,
            repo_name=repo_name,
        )


class PRNotFoundError(GitHubError):
    """Raised when a PR cannot be found.

    Attributes:
        pr_reference: The PR reference that was not found (e.g., 'ml-models#123').
    """

    def __init__(
        self,
        pr_reference: str,
        suggestion: str | None = None,
    ) -> None:
        """Initialize PR not found error.

        Args:
            pr_reference: The PR reference that was not found.
            suggestion: Optional custom suggestion.
        """
        self.pr_reference = pr_reference

        default_suggestion = (
            "Check that the PR number is correct and the PR exists. "
            "Use `gitweave pr list` to see existing PRs."
        )
        super().__init__(
            f"PR not found: {pr_reference}",
            suggestion=suggestion or default_suggestion,
        )


class MergeBlockedError(GitHubError):
    """Raised when merge is blocked by reviews or checks.

    This error indicates that a PR cannot be merged because it hasn't
    met the required conditions (approvals, checks, etc.).

    Attributes:
        pr_number: The PR number that cannot be merged.
        reason: The reason the merge is blocked.
    """

    def __init__(
        self,
        repo_name: str,
        pr_number: int,
        reason: str,
        suggestion: str | None = None,
    ) -> None:
        """Initialize merge blocked error.

        Args:
            repo_name: The repository name.
            pr_number: The PR number.
            reason: Detailed reason for the block.
            suggestion: Optional custom suggestion.
        """
        self.pr_number = pr_number
        self.reason = reason

        default_suggestion = (
            "Ensure the PR has all required approvals and all checks are passing. "
            "Use `gitweave pr review-status` to see the current state."
        )
        super().__init__(
            f"Merge blocked for PR #{pr_number}: {reason}",
            suggestion=suggestion or default_suggestion,
            repo_name=repo_name,
        )


class MergeConflictError(GitHubError):
    """Raised when PR has merge conflicts.

    This error indicates that a PR cannot be merged because it has
    conflicts with the base branch that must be resolved first.

    Attributes:
        pr_number: The PR number with conflicts.
        reason: Additional conflict details.
    """

    def __init__(
        self,
        repo_name: str,
        pr_number: int,
        reason: str,
        suggestion: str | None = None,
    ) -> None:
        """Initialize merge conflict error.

        Args:
            repo_name: The repository name.
            pr_number: The PR number.
            reason: Detailed conflict information.
            suggestion: Optional custom suggestion.
        """
        self.pr_number = pr_number
        self.reason = reason

        default_suggestion = (
            "Resolve merge conflicts by updating your branch with the base branch: "
            "`git fetch origin && git merge origin/main` (or rebase). "
            "Then push the resolved changes."
        )
        super().__init__(
            f"Merge conflict in PR #{pr_number}: {reason}",
            suggestion=suggestion or default_suggestion,
            repo_name=repo_name,
        )


# =============================================================================
# Dependency Errors
# =============================================================================


class DependencyError(GitWeaveError):
    """Errors related to repository dependencies.

    Raised when there are issues with dependency resolution, missing
    dependencies, or dependency conflicts.

    Attributes:
        repo_name: The repository with the dependency issue.
        dependency: The dependency that caused the issue.

    Example:
        >>> raise DependencyError(
        ...     "ml-models",
        ...     "shared-lib",
        ...     "Dependency not found in workspace",
        ...     suggestion="Add shared-lib to registry.yaml and run `gitweave setup`"
        ... )
    """

    def __init__(
        self,
        repo_name: str,
        dependency: str,
        message: str,
        suggestion: str | None = None,
    ) -> None:
        """Initialize dependency error.

        Args:
            repo_name: The repository with the dependency issue.
            dependency: The dependency that caused the issue.
            message: Description of the problem.
            suggestion: Optional recovery suggestion.
        """
        self.repo_name = repo_name
        self.dependency = dependency

        default_suggestion = (
            f"Ensure '{dependency}' is defined in .workspace/registry.yaml "
            "and has been cloned with `gitweave setup`."
        )
        super().__init__(
            f"[{repo_name}] Dependency error with '{dependency}': {message}",
            suggestion=suggestion or default_suggestion,
        )


class MissingDependencyError(DependencyError):
    """Raised when a required dependency is missing from the workspace."""

    def __init__(
        self,
        repo_name: str,
        dependency: str,
        suggestion: str | None = None,
    ) -> None:
        """Initialize missing dependency error.

        Args:
            repo_name: The repository requiring the dependency.
            dependency: The missing dependency.
            suggestion: Optional custom suggestion.
        """
        default_suggestion = (
            f"Add '{dependency}' to .workspace/registry.yaml and run `gitweave setup` to clone it."
        )
        super().__init__(
            repo_name,
            dependency,
            "dependency not found in workspace",
            suggestion=suggestion or default_suggestion,
        )


# =============================================================================
# Validation Errors
# =============================================================================


class ValidationError(GitWeaveError):
    """Errors related to validation checks.

    Raised when input validation fails, such as invalid arguments,
    malformed data, or constraint violations.

    Attributes:
        field: Optional name of the field that failed validation.
        value: Optional value that failed validation.

    Example:
        >>> raise ValidationError(
        ...     "Confidence score must be between 0.0 and 1.0",
        ...     field="confidence",
        ...     value=1.5,
        ...     suggestion="Provide a value between 0.0 and 1.0"
        ... )
    """

    def __init__(
        self,
        message: str,
        suggestion: str | None = None,
        field: str | None = None,
        value: object = None,
    ) -> None:
        """Initialize validation error.

        Args:
            message: The validation error message.
            suggestion: Optional recovery suggestion.
            field: Name of the field that failed validation.
            value: The value that failed validation.
        """
        self.field = field
        self.value = value

        full_message = message
        if field:
            full_message = f"Validation error for '{field}': {message}"

        super().__init__(full_message, suggestion=suggestion)


# =============================================================================
# quire integration errors
# =============================================================================


# gitweave is not on PyPI: the extra installs from GitHub.
QUIRE_INSTALL_SPEC = "gitweave[quire] @ git+https://github.com/AymenKhouja/gitweave.git"


class QuireError(GitWeaveError):
    """Errors from the optional quire integration."""


class QuireNotInstalledError(QuireError):
    """A quire-backed feature was asked for, but quire is not installed."""

    def __init__(self) -> None:
        """Initialize with the install command as the suggestion."""
        super().__init__(
            "This command needs quire, which is not installed.",
            suggestion=f"pip install '{QUIRE_INSTALL_SPEC}'",
        )


class QuireProviderUnavailableError(QuireError):
    """The chosen model provider cannot run: its SDK, binary or model name is missing.

    Attributes:
        provider: The provider that cannot run.
    """

    def __init__(self, provider: str, message: str, suggestion: str) -> None:
        """Initialize with the provider and what to do about it.

        Args:
            provider: The provider name (for example ``anthropic``).
            message: What is missing.
            suggestion: How to fix it.
        """
        self.provider = provider
        super().__init__(message, suggestion=suggestion)


class QuireModelUnavailableError(QuireError):
    """The model quire would use cannot be reached.

    Attributes:
        host: The Ollama host that did not answer.
    """

    def __init__(self, host: str) -> None:
        """Initialize with the host that did not answer.

        Args:
            host: The Ollama host URL.
        """
        self.host = host
        super().__init__(
            f"Cannot reach Ollama at {host}.",
            suggestion="Start it with `ollama serve`, or set quire.host in registry.yaml.",
        )


class QuireModelNotPulledError(QuireModelUnavailableError):
    """Ollama answers, but the model quire would use is not downloaded.

    Attributes:
        host: The Ollama host.
        model: The missing model.
    """

    def __init__(self, host: str, model: str) -> None:
        """Initialize with the host and the missing model.

        Args:
            host: The Ollama host URL.
            model: The model name.
        """
        self.host = host
        self.model = model
        QuireError.__init__(
            self,
            f"Ollama at {host} does not have the model {model}: run `ollama pull {model}`.",
            suggestion=f"ollama pull {model}",
        )


class DiffTooLargeError(QuireError):
    """The diff alone does not fit in the model's context window.

    Attributes:
        diff_tokens: Estimated tokens the diff, commits and instructions need.
        budget_tokens: Tokens the prompt may use.
        num_ctx: The configured context size.
    """

    def __init__(
        self, diff_tokens: int, budget_tokens: int, num_ctx: int, provider: str = "ollama"
    ) -> None:
        """Initialize with the sizes involved.

        Args:
            diff_tokens: Estimated tokens needed.
            budget_tokens: Tokens available for the prompt.
            num_ctx: The configured context size (Ollama only).
            provider: The model provider; only Ollama's window can be raised with --num-ctx.
        """
        self.diff_tokens = diff_tokens
        self.budget_tokens = budget_tokens
        self.num_ctx = num_ctx
        self.provider = provider
        window = f" (num_ctx {num_ctx})" if provider == "ollama" else ""
        need = f"The diff and its instructions need about {diff_tokens} tokens"
        if budget_tokens <= 0:
            # the budget is the window less the room kept for the reply
            message = (
                f"{need}, but the room kept for the model's reply takes the whole "
                f"window{window}: nothing fits."
            )
        else:
            message = f"{need}, but only {budget_tokens} fit in the model's window{window}."
        if provider == "ollama":
            suggestion = (
                "Raise the window with --num-ctx (e.g. --num-ctx 16384), "
                "or use a model with a larger context."
            )
        else:
            suggestion = "Use a model with a larger context, or split the change into smaller PRs."
        super().__init__(message, suggestion=suggestion)


# =============================================================================
# Module exports
# =============================================================================

__all__ = [
    "BranchNotFoundError",
    "CircularDependencyError",
    "CloneError",
    "ConfigError",
    "GitWeaveError",
    "DependencyError",
    "GitBinaryNotFoundError",
    "GitError",
    "GitHubAuthError",
    "GitHubCLINotFoundError",
    "GitHubError",
    "InvalidConfigError",
    "MergeBlockedError",
    "MergeConflictError",
    "MissingDependencyError",
    "PRCreationError",
    "PRNotFoundError",
    "PRUpdateError",
    "QuireError",
    "QuireModelNotPulledError",
    "QuireModelUnavailableError",
    "QuireNotInstalledError",
    "QuireProviderUnavailableError",
    "QUIRE_INSTALL_SPEC",
    "DiffTooLargeError",
    "RegistryNotFoundError",
    "RemoteOperationError",
    "RepositoryNotFoundError",
    "UncommittedChangesError",
    "ValidationError",
    "WorkspaceError",
    "WorkspaceNotFoundError",
]
