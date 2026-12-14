"""GitWeave - Multi-repository workflow orchestration.

GitWeave is a Python library and CLI tool for managing development across multiple
interdependent Git repositories. It provides unified operations for branching,
committing, pushing, and creating pull requests across your entire workspace,
with automatic bidirectional PR linking based on dependency relationships.

Key Features:
    - Unified Workspace Management: Treat multiple repositories as a single workspace
    - Automatic Cross-Linked PRs: Create PRs with automatic bidirectional linking
    - Intelligent Repository Suggestions: Analyze tasks to recommend which repos need changes
    - Provider-Agnostic Architecture: Extensible plugin system for multiple Git providers

Quick Start:
    >>> from gitweave import ConfigManager, GitOperations
    >>> from pathlib import Path
    >>>
    >>> # Load workspace configuration
    >>> config_manager = ConfigManager()
    >>> config = config_manager.load_registry()
    >>> print(config.repo_names)
    ['frontend', 'backend', 'shared-lib']
    >>>
    >>> # Get repository status
    >>> git_ops = GitOperations(config_manager.workspace_root)
    >>> status = git_ops.get_status("frontend")
    >>> print(f"Branch: {status.current_branch}")

Main Exports:
    Core Classes:
        - ConfigManager: Loads and manages workspace configuration
        - WorkspaceConfig: Immutable workspace configuration with dependency resolution
        - RepoConfig: Single repository configuration
        - GitOperations: High-level git operations using GitPython
        - GitHubOperations: GitHub operations using gh CLI

    Protocols:
        - GitOperationsProtocol: Interface for git operations
        - GitHubOperationsProtocol: Interface for GitHub operations

    Exceptions:
        - GitWeaveError: Base exception for all gitweave errors
        - WorkspaceError: Workspace structure/state issues
        - ConfigError: Configuration file issues
        - GitError: Git operation failures
        - GitHubError: GitHub API/CLI issues
        - ValidationError: Input validation failures

    Type Aliases:
        - RepoName: Repository name (str)
        - BranchName: Branch name (str)
        - RepoType: Literal["library", "framework", "deployment", "research"]
        - MergeMethod: Literal["squash", "merge", "rebase"]

    Constants:
        - REPO_TYPES: Valid repository type values
        - MERGE_METHODS: Valid merge method values

Submodules:
    - gitweave.core: Provider-agnostic core abstractions
    - gitweave.cli: Command-line interface
    - gitweave.git: Git operations
    - gitweave.providers: Git hosting provider implementations
    - gitweave.plugins: Plugin infrastructure
    - gitweave.utils: Utility functions
    - gitweave.detector: Repository suggestion engine

See Also:
    - README.md in the gitweave package for detailed documentation
    - https://github.com/your-org/gitweave for source and issues
"""

from gitweave._version import __version__
from gitweave.core.config import (
    ConfigManager,
    RepoConfig,
    WorkspaceConfig,
    get_default_config_manager,
)
from gitweave.core.exceptions import (
    ConfigError,
    GitWeaveError,
    GitError,
    GitHubError,
    ValidationError,
    WorkspaceError,
)
from gitweave.core.protocols import GitHubOperationsProtocol, GitOperationsProtocol
from gitweave.core.types import (
    MERGE_METHODS,
    REPO_TYPES,
    BranchName,
    MergeMethod,
    RepoName,
    RepoType,
)
from gitweave.git.operations import GitOperations
from gitweave.providers.github import GitHubOperations

__all__ = [
    # Version
    "__version__",
    # Core classes
    "ConfigManager",
    "GitOperations",
    "GitHubOperations",
    "get_default_config_manager",
    # Configuration
    "RepoConfig",
    "WorkspaceConfig",
    # Protocols
    "GitOperationsProtocol",
    "GitHubOperationsProtocol",
    # Exceptions
    "GitWeaveError",
    "WorkspaceError",
    "ConfigError",
    "GitError",
    "GitHubError",
    "ValidationError",
    # Type aliases
    "RepoName",
    "BranchName",
    "RepoType",
    "MergeMethod",
    # Constants
    "REPO_TYPES",
    "MERGE_METHODS",
]
