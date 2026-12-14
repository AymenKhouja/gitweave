"""Type definitions for GitWeave.

This module provides strict type definitions using Literal, TypeAlias, and TypedDict
to improve type safety and enable better static analysis with mypy.

Example:
    >>> from gitweave.core.types import RepoType, RepoOption, MergeMethod
    >>> def process_repo(repo_type: RepoType) -> None: ...
    >>> repo_type: RepoType = "library"  # OK
    >>> repo_type: RepoType = "invalid"  # mypy error
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, TypedDict

# =============================================================================
# Type Aliases for Basic Types
# =============================================================================

# Type alias for repository names (non-empty string)
RepoName = str

# Type alias for branch names (non-empty string)
BranchName = str

# Type alias for PR numbers (positive integer)
PRNumber = int


# =============================================================================
# Repository Configuration Types
# =============================================================================

# Literal type for repository types
RepoType = Literal["library", "framework", "deployment", "research"]

# Valid values for RepoType (for runtime validation)
REPO_TYPES: tuple[RepoType, ...] = ("library", "framework", "deployment", "research")

# Default repository type
DEFAULT_REPO_TYPE: RepoType = "library"


# =============================================================================
# CLI Option Types
# =============================================================================

# Literal type for --repos option with special values
# "auto" means modified repos, "all" means all repos
# Other strings are treated as comma-separated repo names
RepoOption = Literal["auto", "all"] | str

# Valid special values for RepoOption
REPO_OPTION_AUTO: Literal["auto"] = "auto"
REPO_OPTION_ALL: Literal["all"] = "all"


# =============================================================================
# Git Operations Types
# =============================================================================

# Literal type for remote names (most common is "origin")
RemoteName = str


class CommitLogEntry(TypedDict):
    """TypedDict for commit log entries from git_ops.get_commit_log().

    Attributes:
        hash: Short commit hash (8 characters).
        author: Commit author name.
        date: ISO 8601 formatted commit date.
        message: First line of the commit message.
    """

    hash: str
    author: str
    date: str
    message: str


# =============================================================================
# GitHub Operations Types
# =============================================================================

# Literal type for PR states
PRState = Literal["open", "closed", "merged", "OPEN", "CLOSED", "MERGED"]

# Literal type for merge methods
MergeMethod = Literal["squash", "merge", "rebase"]

# Valid values for MergeMethod (for runtime validation and help text)
MERGE_METHODS: tuple[MergeMethod, ...] = ("squash", "merge", "rebase")

# Default merge method
DEFAULT_MERGE_METHOD: MergeMethod = "squash"

# Literal type for review decisions from GitHub API
ReviewDecision = Literal["APPROVED", "CHANGES_REQUESTED", "REVIEW_REQUIRED"] | None

# Literal type for review states
ReviewState = Literal[
    "APPROVED",
    "CHANGES_REQUESTED",
    "COMMENTED",
    "DISMISSED",
    "PENDING",
]

# Literal type for check run status
CheckStatus = Literal[
    "COMPLETED",
    "IN_PROGRESS",
    "QUEUED",
    "PENDING",
    "WAITING",
    "REQUESTED",
]

# Literal type for check conclusion
CheckConclusion = (
    Literal[
        "SUCCESS",
        "FAILURE",
        "NEUTRAL",
        "CANCELLED",
        "TIMED_OUT",
        "ACTION_REQUIRED",
        "SKIPPED",
        "STALE",
        "ERROR",
    ]
    | None
)

# Literal type for mergeable state
MergeableState = Literal["MERGEABLE", "CONFLICTING", "UNKNOWN"]


class StatusCheckRollupItem(TypedDict, total=False):
    """TypedDict for status check rollup items from GitHub API.

    This represents items in the statusCheckRollup array, which can be
    either CheckRun or StatusContext objects from GitHub.

    Attributes:
        name: Check run name (from CheckRun).
        context: Context name (from StatusContext).
        status: Check status (from CheckRun).
        state: State (from StatusContext).
        conclusion: Check conclusion (from CheckRun).
        detailsUrl: URL to check details (from CheckRun).
        targetUrl: URL to status target (from StatusContext).
    """

    # CheckRun fields
    name: str
    status: str
    conclusion: str | None
    detailsUrl: str | None

    # StatusContext fields
    context: str
    state: str
    targetUrl: str | None


class PRSummary(TypedDict, total=False):
    """TypedDict for per-repo PR summaries in summaries files.

    Attributes:
        title: PR title.
        body: PR body/description.
    """

    title: str
    body: str


class SummariesFile(TypedDict, total=False):
    """TypedDict for the structure of summaries YAML files.

    Attributes:
        default: Default title/body if not specified per-repo.
        repos: Per-repo summaries mapping repo name to PRSummary.
    """

    default: PRSummary
    repos: dict[str, PRSummary]


# =============================================================================
# Passthrough Types
# =============================================================================


@dataclass(slots=True)
class PassthroughResult:
    """Result of running a git command in a single repository.

    Attributes:
        repo_name: Name of the repository where the command was run.
        returncode: Exit code of the git process.
        stdout: Standard output from the git process.
        stderr: Standard error from the git process.
    """

    repo_name: str
    returncode: int
    stdout: str
    stderr: str


# =============================================================================
# Module Exports
# =============================================================================

__all__ = [
    "DEFAULT_MERGE_METHOD",
    "DEFAULT_REPO_TYPE",
    "MERGE_METHODS",
    "REPO_OPTION_ALL",
    "REPO_OPTION_AUTO",
    "REPO_TYPES",
    "BranchName",
    "CheckConclusion",
    "CheckStatus",
    "CommitLogEntry",
    "MergeMethod",
    "MergeableState",
    "PRNumber",
    "PRState",
    "PRSummary",
    "PassthroughResult",
    "RemoteName",
    "RepoName",
    "RepoOption",
    "RepoType",
    "ReviewDecision",
    "ReviewState",
    "StatusCheckRollupItem",
    "SummariesFile",
]
