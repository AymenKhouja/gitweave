"""GitWeave Core - Provider-agnostic core modules.

This package contains the core abstractions and types that are independent
of any specific Git provider (GitHub, GitLab, etc.).

Modules:
    - protocols: Protocol definitions for Git and GitHub operations
    - exceptions: Custom exception hierarchy
    - types: Type definitions and literals
    - config: Configuration management

Example:
    >>> from gitweave.core import GitOperationsProtocol, GitWeaveError, RepoName
    >>> from gitweave.core.config import ConfigManager
"""

# Import from submodules
from gitweave.core.config import (
    GITWEAVE_PLUGIN_PATH_ENV,
    USER_PLUGIN_DIR,
    ConfigManager,
    ConfigurationError,
    InvalidConfigurationError,
    RepoConfig,
    SuggestionRule,
    WorkspaceConfig,
    clear_plugin_directories_cache,
    discover_plugin_directories,
    get_builtin_plugins_dir,
    get_default_config_manager,
    get_user_plugins_dir,
)
from gitweave.core.exceptions import (
    BranchNotFoundError,
    CircularDependencyError,
    CloneError,
    ConfigError,
    GitWeaveError,
    DependencyError,
    GitError,
    GitHubAuthError,
    GitHubCLINotFoundError,
    GitHubError,
    InvalidConfigError,
    MergeBlockedError,
    MergeConflictError,
    MissingDependencyError,
    PRCreationError,
    PRNotFoundError,
    PRUpdateError,
    RegistryNotFoundError,
    RemoteOperationError,
    RepositoryNotFoundError,
    UncommittedChangesError,
    ValidationError,
    WorkspaceError,
    WorkspaceNotFoundError,
)
from gitweave.core.protocols import (
    GitHubOperationsProtocol,
    GitOperationsProtocol,
)
from gitweave.core.types import (
    DEFAULT_MERGE_METHOD,
    DEFAULT_REPO_TYPE,
    MERGE_METHODS,
    REPO_OPTION_ALL,
    REPO_OPTION_AUTO,
    REPO_TYPES,
    BranchName,
    CheckConclusion,
    CheckStatus,
    CommitLogEntry,
    MergeableState,
    MergeMethod,
    PRNumber,
    PRState,
    PRSummary,
    RemoteName,
    RepoName,
    RepoOption,
    RepoType,
    ReviewDecision,
    ReviewState,
    StatusCheckRollupItem,
    SummariesFile,
)

__all__ = [
    # Config
    "ConfigManager",
    "ConfigurationError",
    "GITWEAVE_PLUGIN_PATH_ENV",
    "InvalidConfigurationError",
    "RepoConfig",
    "SuggestionRule",
    "USER_PLUGIN_DIR",
    "WorkspaceConfig",
    "clear_plugin_directories_cache",
    "discover_plugin_directories",
    "get_builtin_plugins_dir",
    "get_default_config_manager",
    "get_user_plugins_dir",
    # Exceptions
    "BranchNotFoundError",
    "CircularDependencyError",
    "CloneError",
    "ConfigError",
    "GitWeaveError",
    "DependencyError",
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
    "RegistryNotFoundError",
    "RemoteOperationError",
    "RepositoryNotFoundError",
    "UncommittedChangesError",
    "ValidationError",
    "WorkspaceError",
    "WorkspaceNotFoundError",
    # Protocols
    "GitHubOperationsProtocol",
    "GitOperationsProtocol",
    # Types
    "BranchName",
    "CheckConclusion",
    "CheckStatus",
    "CommitLogEntry",
    "DEFAULT_MERGE_METHOD",
    "DEFAULT_REPO_TYPE",
    "MERGE_METHODS",
    "MergeMethod",
    "MergeableState",
    "PRNumber",
    "PRState",
    "PRSummary",
    "REPO_OPTION_ALL",
    "REPO_OPTION_AUTO",
    "REPO_TYPES",
    "RemoteName",
    "RepoName",
    "RepoOption",
    "RepoType",
    "ReviewDecision",
    "ReviewState",
    "StatusCheckRollupItem",
    "SummariesFile",
]
