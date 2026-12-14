"""GitHub provider for GitWeave.

This module provides the GitHub integration for GitWeave, including:
- GitHubProvider: Provider plugin implementing ProviderPlugin protocol
- GitHubOperations: Operations class implementing ProviderOperationsProtocol
- Data types: PRInfo, ReviewInfo, CheckRun, PRReviewStatus
- PR commands: Create, list, merge, open, checks, review, etc.

Example:
    >>> from gitweave.providers.github import GitHubProvider, GitHubOperations
    >>> from gitweave.providers import register_provider
    >>>
    >>> # Register the provider
    >>> provider = GitHubProvider()
    >>> register_provider(provider)
    >>>
    >>> # Create operations instance
    >>> ops = GitHubOperations(Path("/workspace"))
    >>> if ops.check_authenticated():
    ...     pr = ops.create_pr("my-repo", "Title", "Body")
    ...     print(pr.url)
"""

from __future__ import annotations

# Import data types
from gitweave.providers.github.data_types import (
    CheckRun,
    PRInfo,
    PRReviewStatus,
    ReviewInfo,
)

# Import operations
from gitweave.providers.github.operations import (
    GitHubOperationError,
    GitHubOperations,
    RepoNotFoundError,
)

# Import provider
from gitweave.providers.github.provider import GitHubProvider

__all__ = [
    # Provider
    "GitHubProvider",
    # Operations
    "GitHubOperations",
    "GitHubOperationError",
    "RepoNotFoundError",
    # Data types
    "CheckRun",
    "PRInfo",
    "PRReviewStatus",
    "ReviewInfo",
]
