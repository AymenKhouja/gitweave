"""Git operations module.

This module provides provider-agnostic git operations using GitPython.
It wraps common git commands for repository management, status checking,
and branch operations.

Example:
    >>> from gitweave.git import GitOperations, GitStatus, DiffSummary
    >>> from pathlib import Path
    >>> git_ops = GitOperations(Path("/home/user/workspace"))
    >>> status = git_ops.get_status("my-repo")
    >>> print(f"Branch: {status.current_branch}, Dirty: {status.is_dirty}")
"""

from gitweave.git.operations import (
    DiffSummary,
    GitOperations,
    GitStatus,
)

__all__ = [
    "DiffSummary",
    "GitOperations",
    "GitStatus",
]
