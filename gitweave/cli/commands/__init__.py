"""CLI commands for gitweave - provider-agnostic commands.

This module contains the core CLI commands that work across all providers.
Commands are organized in this directory to separate provider-agnostic
functionality from provider-specific features.

Commands:
    setup: Create a workspace and clone its repositories
    status: Show status of all repositories
    diff: Show changes across repositories
    sync: Sync repositories with remote
    push: Push branches to remote
    branch: Create consistent branch across repositories
    checkout: Checkout branch across repositories
    commit: Commit changes across repositories
    suggest: Suggest which repositories might need changes
"""

from __future__ import annotations

# Import all commands for easy access
from gitweave.cli.commands.branch import branch, checkout
from gitweave.cli.commands.commit import commit
from gitweave.cli.commands.setup import setup
from gitweave.cli.commands.status import diff, status
from gitweave.cli.commands.suggest import suggest
from gitweave.cli.commands.sync import push, sync

__all__ = [
    # Init command
    "setup",
    # Status commands
    "diff",
    "status",
    # Sync commands
    "push",
    "sync",
    # Branch commands
    "branch",
    "checkout",
    # Commit command
    "commit",
    # Suggest command
    "suggest",
]
