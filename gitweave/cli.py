"""Command-line interface for gitweave (backward compatibility module).

This module re-exports all public symbols from the new gitweave.cli package
for backwards compatibility. New code should import directly from gitweave.cli.

The CLI has been refactored into the following modules:
- gitweave.cli: Main CLI group, WorkspaceContext, entry point
- gitweave.cli.helpers: Shared utilities and error handling
- gitweave.cli.init_cmd: init command
- gitweave.cli.status_cmd: status, diff commands
- gitweave.cli.sync_cmd: sync, push commands
- gitweave.cli.branch_cmd: branch, checkout commands
- gitweave.cli.commit_cmd: commit command
- gitweave.cli.pr_commands: PR subcommand group
- gitweave.cli.suggest_cmd: suggest command
"""

from __future__ import annotations

# Re-export everything from the new package structure
from gitweave.cli import (
    # Constants
    DEFAULT_REGISTRY_TEMPLATE,
    # Backwards compatibility
    ConfigurationError,
    GitWeaveContext,
    WorkspaceContext,
    # Utilities (exported for backwards compat)
    _parse_pr_reference,
    # Main CLI components
    cli,
    console,
    gitweave_error_handler,
    # Error handling
    display_error,
    handle_gitweave_errors,
    main,
    pass_context,
)
from gitweave.cli.helpers import (
    get_full_diff as _get_full_diff,
)

# Re-export helpers with underscore prefix for backwards compatibility
from gitweave.cli.helpers import (
    resolve_repos as _resolve_repos,
)
from gitweave.cli.helpers import (
    validate_repos_exist as _validate_repos_exist,
)

__all__ = [
    "DEFAULT_REGISTRY_TEMPLATE",
    "ConfigurationError",
    "GitWeaveContext",
    "WorkspaceContext",
    "_get_full_diff",
    "_parse_pr_reference",
    "_resolve_repos",
    "_validate_repos_exist",
    "cli",
    "console",
    "gitweave_error_handler",
    "display_error",
    "handle_gitweave_errors",
    "main",
    "pass_context",
]
