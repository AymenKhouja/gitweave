"""GitHub provider data types.

This module defines the data classes used by the GitHub provider to represent
pull request information, reviews, and check runs. These classes implement
the protocols defined in gitweave.providers.base.

Example:
    >>> from gitweave.providers.github.data_types import PRInfo
    >>> pr = PRInfo(
    ...     repo="ml-models",
    ...     number=42,
    ...     url="https://github.com/org/ml-models/pull/42",
    ...     title="Add new feature"
    ... )
    >>> pr.number
    42
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from gitweave.core.types import (
        CheckConclusion,
        CheckStatus,
        MergeableState,
        PRNumber,
        PRState,
        RepoName,
        ReviewDecision,
        ReviewState,
    )


@dataclass(slots=True)
class PRInfo:
    """Information about a created pull request.

    Implements PRInfoProtocol from gitweave.providers.base.

    Attributes:
        repo: The repository name.
        number: The PR number (positive integer).
        url: The URL to the PR.
        title: The PR title.
        state: The PR state. One of "open", "closed", "merged" (or uppercase variants).

    Example:
        >>> pr = PRInfo(
        ...     repo="ml-models",
        ...     number=42,
        ...     url="https://github.com/org/ml-models/pull/42",
        ...     title="Add new feature"
        ... )
        >>> pr.number
        42
    """

    repo: RepoName
    number: PRNumber
    url: str
    title: str
    state: PRState = "open"


@dataclass(slots=True)
class ReviewInfo:
    """Individual review on a pull request.

    Implements ReviewInfoProtocol from gitweave.providers.base.

    Attributes:
        author: The GitHub username of the reviewer.
        state: Review state. One of: "APPROVED", "CHANGES_REQUESTED",
            "COMMENTED", "DISMISSED", "PENDING".
        submitted_at: ISO 8601 timestamp when the review was submitted.

    Example:
        >>> review = ReviewInfo(
        ...     author="reviewer1",
        ...     state="APPROVED",
        ...     submitted_at="2024-01-15T10:30:00Z"
        ... )
        >>> review.state
        'APPROVED'
    """

    author: str
    state: ReviewState
    submitted_at: str


@dataclass(slots=True)
class CheckRun:
    """Individual CI/CD check run.

    Implements CheckRunProtocol from gitweave.providers.base.

    Attributes:
        name: The name of the check (e.g., "pytest", "lint", "build").
        status: Check status. One of: "COMPLETED", "IN_PROGRESS", "QUEUED",
            "PENDING", "WAITING", "REQUESTED".
        conclusion: Final result when completed. One of: "SUCCESS", "FAILURE",
            "NEUTRAL", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "SKIPPED",
            "STALE", "ERROR". None if the check is not yet completed.
        details_url: URL to view check details (may be None).

    Example:
        >>> check = CheckRun(
        ...     name="pytest",
        ...     status="COMPLETED",
        ...     conclusion="SUCCESS",
        ...     details_url="https://github.com/..."
        ... )
        >>> check.conclusion
        'SUCCESS'
    """

    name: str
    status: CheckStatus
    conclusion: CheckConclusion
    details_url: str | None


@dataclass(slots=True)
class PRReviewStatus:
    """Complete review status for a pull request.

    Implements PRReviewStatusProtocol from gitweave.providers.base.

    Aggregates all review-related information for a PR including reviews,
    CI/CD checks, and merge readiness.

    Attributes:
        pr_info: Basic PR information.
        review_decision: Overall review decision. One of: "APPROVED",
            "CHANGES_REQUESTED", "REVIEW_REQUIRED", or None if no reviews required.
        reviews: List of individual reviews.
        mergeable: Merge state. One of: "MERGEABLE", "CONFLICTING", "UNKNOWN".
        checks_passing: Whether all required checks are passing.
        checks: List of individual check runs.
        num_approvals: Count of approving reviews.
        num_changes_requested: Count of changes-requested reviews.
        num_comments: Count of comment-only reviews (no approval/rejection).

    Example:
        >>> status = PRReviewStatus(
        ...     pr_info=pr,
        ...     review_decision="APPROVED",
        ...     reviews=[...],
        ...     mergeable="MERGEABLE",
        ...     checks_passing=True,
        ...     checks=[...],
        ...     num_approvals=2,
        ...     num_changes_requested=0,
        ...     num_comments=1
        ... )
        >>> status.checks_passing
        True
    """

    pr_info: PRInfo
    review_decision: ReviewDecision
    reviews: list[ReviewInfo]
    mergeable: MergeableState
    checks_passing: bool
    checks: list[CheckRun]
    num_approvals: int
    num_changes_requested: int
    num_comments: int


__all__ = [
    "CheckRun",
    "PRInfo",
    "PRReviewStatus",
    "ReviewInfo",
]
