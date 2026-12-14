"""Provider abstraction layer base classes and protocols.

This module defines the abstract interface for Git hosting providers (GitHub, GitLab,
Bitbucket, etc.). It uses Python's Protocol system for structural typing, allowing
providers to implement the interface without inheritance.

CORE (must be in protocol - universal operations):
    - check_authenticated() - All providers need auth verification
    - check_cli_installed() - For CLI-based providers (gh, glab)
    - can_create_pr() - Pre-validation before PR creation
    - get_pr_for_branch() - Find PR/MR by branch name
    - create_pr() - Create a pull/merge request
    - create_prs_linked() - GitWeave's core cross-repo linking feature
    - update_pr_body() - Update PR description
    - update_pr_title() - Update PR title
    - get_pr_body() - Retrieve PR description
    - get_pr_status() - Basic PR info (number, state, url)
    - get_pr_review_status() - Review/approval/check status
    - merge_pr() - Merge a pull/merge request
    - list_prs() - List open PRs (added - needed for gitweave pr list)
    - close_pr() - Close without merging (added)

OPTIONAL (provider-specific, not universal):
    - get_pr_checks() - Can be derived from get_pr_review_status().checks
    - get_current_branch_pr_status() - Convenience method
    - request_reviewers() - Not all providers have this API
    - add_labels() / remove_labels() - Label support varies

REDUNDANT (removed from provider protocol):
    - get_current_branch() - Use GitOperations instead (git operation, not provider)
    - get_default_branch() - Can be git-based; optional in provider

GITHUB-SPECIFIC (not in protocol):
    - Projects Classic integration
    - GitHub Actions specifics
    - GitHub-specific API fields

Provider URL Patterns:
----------------------
Each provider should define URL patterns to enable auto-detection from remote URLs:
- GitHub: github.com, github.*.com (enterprise)
- GitLab: gitlab.com, gitlab.*.*, any GitLab self-hosted
- Bitbucket: bitbucket.org, bitbucket.*.com

Example:
    >>> from gitweave.providers import ProviderPlugin, get_provider_registry
    >>>
    >>> class MyProvider(ProviderPlugin):
    ...     @property
    ...     def name(self) -> str:
    ...         return "my-provider"
    ...     # ... implement other required methods
    ...
    >>> get_provider_registry().register(MyProvider())
"""

from __future__ import annotations

from abc import abstractmethod
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from pathlib import Path

    import click

    from gitweave.core.types import BranchName, MergeMethod, PRNumber, PRState, RepoName

from collections.abc import Sequence

# =============================================================================
# Data Protocols (for PR/MR information)
# =============================================================================


@runtime_checkable
class PRInfoProtocol(Protocol):
    """Protocol for basic pull/merge request information.

    This protocol defines the minimal information that all providers must return
    when querying PR/MR status. Providers can return their own dataclasses that
    satisfy this protocol.

    Attributes:
        repo: Repository name where the PR exists.
        number: PR/MR number (positive integer).
        url: Full URL to view the PR/MR in browser.
        title: PR/MR title.
        state: Current state. Common values: "open", "closed", "merged".

    Example:
        >>> @dataclass
        ... class GitLabMRInfo:
        ...     repo: str
        ...     number: int
        ...     url: str
        ...     title: str
        ...     state: str
        ...
        >>> mr = GitLabMRInfo("my-repo", 42, "https://...", "Title", "open")
        >>> isinstance(mr, PRInfoProtocol)
        True
    """

    @property
    def repo(self) -> str:
        """Repository name."""
        ...

    @property
    def number(self) -> int:
        """PR/MR number."""
        ...

    @property
    def url(self) -> str:
        """Full URL to the PR/MR."""
        ...

    @property
    def title(self) -> str:
        """PR/MR title."""
        ...

    @property
    def state(self) -> str:
        """Current state (open, closed, merged)."""
        ...


@runtime_checkable
class ReviewInfoProtocol(Protocol):
    """Protocol for individual review information.

    Represents a single review submitted on a PR/MR.

    Attributes:
        author: Username of the reviewer.
        state: Review state (APPROVED, CHANGES_REQUESTED, COMMENTED, etc.).
        submitted_at: ISO 8601 timestamp when review was submitted.
    """

    @property
    def author(self) -> str:
        """Username of the reviewer."""
        ...

    @property
    def state(self) -> str:
        """Review state (APPROVED, CHANGES_REQUESTED, COMMENTED, DISMISSED, PENDING)."""
        ...

    @property
    def submitted_at(self) -> str:
        """ISO 8601 timestamp when review was submitted."""
        ...


@runtime_checkable
class CheckRunProtocol(Protocol):
    """Protocol for CI/CD check run information.

    Represents a single CI/CD check (GitHub Actions, GitLab CI, etc.).

    Attributes:
        name: Check name (e.g., "pytest", "lint", "build").
        status: Check status (COMPLETED, IN_PROGRESS, QUEUED, etc.).
        conclusion: Final result when completed (SUCCESS, FAILURE, etc.), or None.
        details_url: URL to view check details, or None if not available.
    """

    @property
    def name(self) -> str:
        """Check name (e.g., 'pytest', 'build')."""
        ...

    @property
    def status(self) -> str:
        """Check status (COMPLETED, IN_PROGRESS, QUEUED, PENDING, WAITING)."""
        ...

    @property
    def conclusion(self) -> str | None:
        """Final result when completed (SUCCESS, FAILURE, etc.), or None."""
        ...

    @property
    def details_url(self) -> str | None:
        """URL to view check details, or None."""
        ...


@runtime_checkable
class PRReviewStatusProtocol(Protocol):
    """Protocol for PR/MR review status.

    Aggregates all review-related information including individual reviews,
    CI/CD checks, and merge readiness.

    Attributes:
        pr_info: Basic PR/MR information.
        review_decision: Overall review decision (APPROVED, CHANGES_REQUESTED,
            REVIEW_REQUIRED), or None if reviews not required.
        reviews: List of individual reviews.
        mergeable: Merge state (MERGEABLE, CONFLICTING, UNKNOWN).
        checks_passing: Whether all required checks are passing.
        checks: List of CI/CD check runs.
        num_approvals: Count of approving reviews.
        num_changes_requested: Count of changes-requested reviews.
        num_comments: Count of comment-only reviews.
    """

    @property
    def pr_info(self) -> PRInfoProtocol:
        """Basic PR/MR information."""
        ...

    @property
    def review_decision(self) -> str | None:
        """Overall review decision (APPROVED, CHANGES_REQUESTED, REVIEW_REQUIRED)."""
        ...

    @property
    def reviews(self) -> Sequence[ReviewInfoProtocol]:
        """List of individual reviews."""
        ...

    @property
    def mergeable(self) -> str:
        """Merge state (MERGEABLE, CONFLICTING, UNKNOWN)."""
        ...

    @property
    def checks_passing(self) -> bool:
        """Whether all required checks are passing."""
        ...

    @property
    def checks(self) -> Sequence[CheckRunProtocol]:
        """List of CI/CD check runs."""
        ...

    @property
    def num_approvals(self) -> int:
        """Count of approving reviews."""
        ...

    @property
    def num_changes_requested(self) -> int:
        """Count of changes-requested reviews."""
        ...

    @property
    def num_comments(self) -> int:
        """Count of comment-only reviews."""
        ...


# =============================================================================
# Provider Operations Protocol
# =============================================================================


@runtime_checkable
class ProviderOperationsProtocol(Protocol):
    """Protocol for provider-specific operations (GitHub, GitLab, Bitbucket, etc.).

    This protocol defines the interface that all providers must implement for
    remote repository operations like PR/MR creation, reviews, and merging.

    The protocol is designed to be provider-agnostic while covering the core
    operations needed by GitWeave. Optional operations (like label management)
    should be checked via hasattr() or separate protocols.

    Attributes:
        workspace_root: Root directory of the workspace.
        repos_dir: Directory containing repository checkouts.

    Example:
        >>> class GitLabOperations:
        ...     def __init__(self, workspace_root: Path) -> None:
        ...         self.workspace_root = workspace_root
        ...         self.repos_dir = workspace_root / "repos"
        ...
        ...     def check_authenticated(self) -> bool:
        ...         # Check glab auth status
        ...         ...
        ...
        >>> ops = GitLabOperations(Path("/workspace"))
        >>> isinstance(ops, ProviderOperationsProtocol)
        True
    """

    @property
    def workspace_root(self) -> Path:
        """Root directory of the workspace."""
        ...

    @property
    def repos_dir(self) -> Path:
        """Directory containing repository checkouts."""
        ...

    # -------------------------------------------------------------------------
    # Authentication and CLI
    # -------------------------------------------------------------------------

    def check_authenticated(self) -> bool:
        """Check if the provider CLI/API is authenticated.

        Returns:
            True if authenticated and ready to make API calls.

        Example:
            >>> if not ops.check_authenticated():
            ...     print("Run: gh auth login")
        """
        ...

    def check_cli_installed(self) -> bool:
        """Check if the provider CLI is installed (if applicable).

        For providers that use a CLI tool (gh, glab), this verifies the tool
        is installed and in PATH. For API-only providers, may return True.

        Returns:
            True if the CLI is installed or not required.
        """
        ...

    # -------------------------------------------------------------------------
    # Pre-creation Validation
    # -------------------------------------------------------------------------

    def can_create_pr(self, repo_name: RepoName) -> tuple[bool, str | None]:
        """Check if a PR/MR can be created for this repository.

        Performs validation checks before attempting PR creation:
        - Repository exists
        - Has a remote configured
        - Current branch is not the default branch
        - Branch is pushed to remote
        - No existing PR for this branch

        Args:
            repo_name: Name of the repository.

        Returns:
            Tuple of (can_create, error_message). If can_create is True,
            error_message is None. Otherwise, explains why PR cannot be created.

        Example:
            >>> can_create, error = ops.can_create_pr("my-repo")
            >>> if not can_create:
            ...     print(f"Cannot create PR: {error}")
        """
        ...

    # -------------------------------------------------------------------------
    # PR/MR Creation
    # -------------------------------------------------------------------------

    def create_pr(
        self,
        repo_name: RepoName,
        title: str,
        body: str,
        base: BranchName = "main",
        draft: bool = False,
    ) -> PRInfoProtocol:
        """Create a pull/merge request.

        Args:
            repo_name: Name of the repository.
            title: PR/MR title.
            body: PR/MR description.
            base: Target branch to merge into (default: "main").
            draft: Whether to create as draft/WIP (default: False).

        Returns:
            PRInfoProtocol with details about the created PR/MR.

        Raises:
            RepositoryNotFoundError: If repository directory not found.
            PRCreationError: If PR/MR creation fails.

        Example:
            >>> pr = ops.create_pr("my-repo", "Add feature", "Description...")
            >>> print(f"Created: {pr.url}")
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
    ) -> dict[RepoName, PRInfoProtocol]:
        """Create PRs in multiple repos with automatic cross-linking.

        This is GitWeave's core feature. Creates PRs in dependency order,
        with each PR's body including links to related PRs in other repos.

        Args:
            repo_names: List of repository names to create PRs in.
            title: PR title (used for all PRs).
            body: PR description (base template for all PRs).
            pr_template: Optional template for PR body formatting.
            base: Target branch to merge into (default: "main").
            draft: Whether to create as drafts (default: False).

        Returns:
            Dictionary mapping repository names to their PRInfoProtocol objects.

        Raises:
            PRCreationError: If PR creation fails for any repository.

        Example:
            >>> prs = ops.create_prs_linked(
            ...     ["ml-models", "api-service"],
            ...     "Add new feature",
            ...     "Cross-repo feature implementation"
            ... )
            >>> for repo, pr in prs.items():
            ...     print(f"{repo}: {pr.url}")
        """
        ...

    # -------------------------------------------------------------------------
    # PR/MR Retrieval
    # -------------------------------------------------------------------------

    def get_pr_for_branch(
        self,
        repo_name: RepoName,
        branch: BranchName,
    ) -> PRInfoProtocol | None:
        """Get existing PR/MR for a branch.

        Args:
            repo_name: Name of the repository.
            branch: Branch name to find PR/MR for.

        Returns:
            PRInfoProtocol if a PR/MR exists for the branch, None otherwise.

        Example:
            >>> pr = ops.get_pr_for_branch("my-repo", "feature-branch")
            >>> if pr:
            ...     print(f"PR #{pr.number}: {pr.title}")
        """
        ...

    def get_merged_pr_heads(self, repo_name: RepoName, branch: str) -> list[str]:
        """Head commit SHAs of merged PRs opened from ``branch`` (empty if none)."""
        ...

    def get_pr_status(
        self,
        repo_name: RepoName,
        pr_number: PRNumber,
    ) -> PRInfoProtocol | None:
        """Get basic status of an existing PR/MR.

        Args:
            repo_name: Name of the repository.
            pr_number: PR/MR number.

        Returns:
            PRInfoProtocol with current status, or None if not found.

        Example:
            >>> pr = ops.get_pr_status("my-repo", 42)
            >>> if pr:
            ...     print(f"State: {pr.state}")
        """
        ...

    def get_pr_review_status(
        self,
        repo_name: RepoName,
        pr_number: PRNumber,
    ) -> PRReviewStatusProtocol | None:
        """Get review status for a PR/MR.

        Fetches review status, CI/CD checks, and merge readiness.

        Args:
            repo_name: Name of the repository.
            pr_number: PR/MR number.

        Returns:
            PRReviewStatusProtocol with all review/check data, or None if not found.

        Example:
            >>> status = ops.get_pr_review_status("my-repo", 42)
            >>> if status:
            ...     print(f"Approvals: {status.num_approvals}")
            ...     print(f"Checks passing: {status.checks_passing}")
        """
        ...

    def list_prs(
        self,
        repo_name: RepoName,
        state: PRState = "open",
        limit: int = 30,
    ) -> Sequence[PRInfoProtocol]:
        """List PRs/MRs for a repository.

        Args:
            repo_name: Name of the repository.
            state: Filter by state (open, closed, merged, all). Default: "open".
            limit: Maximum number of PRs to return. Default: 30.

        Returns:
            List of PRInfoProtocol objects matching the criteria.

        Example:
            >>> prs = ops.list_prs("my-repo", state="open")
            >>> for pr in prs:
            ...     print(f"#{pr.number}: {pr.title}")
        """
        ...

    # -------------------------------------------------------------------------
    # PR/MR Updates
    # -------------------------------------------------------------------------

    def update_pr_body(
        self,
        repo_name: RepoName,
        pr_number: PRNumber,
        new_body: str,
    ) -> None:
        """Update PR/MR description.

        Args:
            repo_name: Name of the repository.
            pr_number: PR/MR number to update.
            new_body: New description/body text.

        Raises:
            RepositoryNotFoundError: If repository directory not found.
            PRUpdateError: If the update fails.

        Example:
            >>> ops.update_pr_body("my-repo", 42, "Updated description")
        """
        ...

    def update_pr_title(
        self,
        repo_name: RepoName,
        pr_number: PRNumber,
        new_title: str,
    ) -> None:
        """Update PR/MR title.

        Args:
            repo_name: Name of the repository.
            pr_number: PR/MR number to update.
            new_title: New title.

        Raises:
            RepositoryNotFoundError: If repository directory not found.
            PRUpdateError: If the update fails.

        Example:
            >>> ops.update_pr_title("my-repo", 42, "New title")
        """
        ...

    def get_pr_body(
        self,
        repo_name: RepoName,
        pr_number: PRNumber,
    ) -> str | None:
        """Get the current body/description of a PR/MR.

        Args:
            repo_name: Name of the repository.
            pr_number: PR/MR number.

        Returns:
            PR/MR body text, or None if not found.

        Example:
            >>> body = ops.get_pr_body("my-repo", 42)
            >>> if body:
            ...     print(body[:100])
        """
        ...

    def close_pr(
        self,
        repo_name: RepoName,
        pr_number: PRNumber,
    ) -> None:
        """Close a PR/MR without merging.

        Args:
            repo_name: Name of the repository.
            pr_number: PR/MR number to close.

        Raises:
            RepositoryNotFoundError: If repository directory not found.
            PRUpdateError: If closing fails.

        Example:
            >>> ops.close_pr("my-repo", 42)
        """
        ...

    # -------------------------------------------------------------------------
    # Merging
    # -------------------------------------------------------------------------

    def merge_pr(
        self,
        repo_name: RepoName,
        pr_number: PRNumber,
        merge_method: MergeMethod = "squash",
        delete_branch: bool = False,
        auto: bool = False,
    ) -> None:
        """Merge a pull/merge request.

        Args:
            repo_name: Name of the repository.
            pr_number: PR/MR number to merge.
            merge_method: Merge strategy (squash, merge, rebase). Default: "squash".
            delete_branch: Delete source branch after merge. Default: False.
            auto: Enable auto-merge when checks pass. Default: False.

        Raises:
            RepositoryNotFoundError: If repository directory not found.
            MergeConflictError: If there are merge conflicts.
            MergeBlockedError: If merge is blocked by reviews/checks.
            PRUpdateError: If merge fails for other reasons.

        Example:
            >>> ops.merge_pr("my-repo", 42, merge_method="squash", delete_branch=True)
        """
        ...



# =============================================================================
# Provider Plugin Protocol
# =============================================================================


@runtime_checkable
class ProviderPlugin(Protocol):
    """Protocol for provider plugins.

    A provider plugin encapsulates all provider-specific functionality:
    - Provider identification and URL matching
    - Operations factory (creates ProviderOperationsProtocol instances)
    - CLI commands specific to the provider
    - Plugin system for extending PR commands

    Each provider (GitHub, GitLab, Bitbucket) implements this protocol to
    integrate with GitWeave's provider registry. Providers manage their own
    plugin systems, allowing for provider-specific extensions.

    Plugin System:
        Each provider has its own plugin system scoped to that provider:
        - Built-in plugins: gitweave/providers/<provider>/plugins/commands/
        - User plugins: ~/.gitweave/providers/<provider>/plugins/
        - Env plugins: GITWEAVE_PLUGIN_PATH/<provider>/

    Example:
        >>> class GitHubProvider:
        ...     @property
        ...     def name(self) -> str:
        ...         return "github"
        ...
        ...     @property
        ...     def display_name(self) -> str:
        ...         return "GitHub"
        ...
        ...     @property
        ...     def url_patterns(self) -> list[str]:
        ...         return [r"github\\.com", r"github\\.[^.]+\\.com"]
        ...
        ...     def create_operations(self, workspace_root: Path) -> ProviderOperationsProtocol:
        ...         return GitHubOperations(workspace_root)
        ...
        ...     def get_pr_commands(self) -> click.Group:
        ...         # Returns PR group with all plugins loaded
        ...         return self._pr_group
        ...
        ...     def load_plugins(self, plugin_paths=None) -> None:
        ...         # Load plugins from default and custom paths
        ...         ...
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Provider identifier (lowercase, no spaces).

        Used as the key in the provider registry and in configuration.
        Examples: "github", "gitlab", "bitbucket"

        Returns:
            Provider identifier string.
        """
        ...

    @property
    @abstractmethod
    def display_name(self) -> str:
        """Human-readable provider name for display.

        Used in UI messages and documentation.
        Examples: "GitHub", "GitLab", "Bitbucket"

        Returns:
            Human-readable name.
        """
        ...

    @property
    @abstractmethod
    def url_patterns(self) -> list[str]:
        """Regex patterns to match this provider's remote URLs.

        Used for auto-detection of provider from repository remote URLs.
        Patterns should match against the full remote URL.

        Examples:
            GitHub: [r"github\\.com", r"github\\.[^.]+\\.com"]
            GitLab: [r"gitlab\\.com", r"gitlab\\.[^.]+"]
            Bitbucket: [r"bitbucket\\.org"]

        Returns:
            List of regex pattern strings.
        """
        ...

    @abstractmethod
    def create_operations(self, workspace_root: Path) -> ProviderOperationsProtocol:
        """Create an operations instance for this provider.

        Factory method that creates the provider-specific operations class.
        The returned instance must satisfy ProviderOperationsProtocol.

        Args:
            workspace_root: Root directory of the workspace.

        Returns:
            ProviderOperationsProtocol implementation for this provider.

        Example:
            >>> provider = GitHubProvider()
            >>> ops = provider.create_operations(Path("/workspace"))
            >>> isinstance(ops, ProviderOperationsProtocol)
            True
        """
        ...

    def get_cli_group(self) -> click.Group | None:
        """Get provider-specific CLI command group (optional).

        Providers can return a Click command group with provider-specific
        commands that extend or replace the default PR commands.

        Returns None to use the default PR commands.

        Returns:
            Click command group, or None for default commands.

        Note:
            This method is deprecated in favor of get_pr_commands() which
            returns the command group with plugins already loaded.
        """
        ...

    def get_pr_commands(self) -> click.Group:
        """Get PR command group with all registered plugins.

        Returns the Click command group containing all PR subcommands,
        including both built-in commands and loaded plugins.

        Returns:
            Click command group with PR commands and plugins.

        Example:
            >>> provider = GitHubProvider()
            >>> pr_group = provider.get_pr_commands()
            >>> "create" in pr_group.commands
            True
        """
        ...

    def load_plugins(self, plugin_paths: list[Path] | None = None) -> None:
        """Load plugins for this provider from default and custom paths.

        Discovers and loads plugins from:
        1. Built-in: gitweave/providers/<provider>/plugins/commands/
        2. User: ~/.gitweave/providers/<provider>/plugins/
        3. Env: GITWEAVE_PLUGIN_PATH/<provider>/
        4. Custom paths provided as argument

        Args:
            plugin_paths: Optional additional paths to search for plugins.

        Example:
            >>> provider = GitHubProvider()
            >>> provider.load_plugins()  # Load from default paths
            >>> provider.load_plugins([Path("/custom/plugins")])  # Add custom path
        """
        ...

    def get_plugin_registry(self) -> object:
        """Get this provider's plugin registry.

        Returns the provider-specific plugin registry containing all
        registered plugins. The registry type depends on the provider
        implementation.

        Returns:
            The provider's plugin registry instance.

        Example:
            >>> provider = GitHubProvider()
            >>> registry = provider.get_plugin_registry()
            >>> "create" in registry
            True
        """
        ...

    def initialize(self) -> None:
        """Initialize the provider plugin (optional).

        Called when the provider is registered. Can be used for one-time
        setup like verifying CLI tools are installed.

        The default implementation does nothing.
        """
        ...

    def cleanup(self) -> None:
        """Clean up provider resources (optional).

        Called when the provider is unregistered or the application exits.

        The default implementation does nothing.
        """
        ...


# =============================================================================
# Module Exports
# =============================================================================

__all__ = [
    "CheckRunProtocol",
    "PRInfoProtocol",
    "PRReviewStatusProtocol",
    "ProviderOperationsProtocol",
    "ProviderPlugin",
    "ReviewInfoProtocol",
]
