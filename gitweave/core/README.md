# GitWeave Core Module

**Provider-agnostic core abstractions for multi-repository workflow orchestration.**

The `gitweave.core` module contains the foundational abstractions that are independent of any specific Git hosting provider (GitHub, GitLab, etc.). It provides configuration management, type definitions, protocol interfaces, and an exception hierarchy.

## Module Structure

```
core/
├── __init__.py      # Module exports and public API
├── config.py        # Configuration management (ConfigManager, WorkspaceConfig, RepoConfig)
├── types.py         # Type definitions and literals (RepoType, MergeMethod, etc.)
├── protocols.py     # Protocol interfaces for Git and GitHub operations
└── exceptions.py    # Exception hierarchy with actionable error messages
```

## Quick Reference

### Configuration Classes

| Class | Purpose |
|-------|---------|
| `ConfigManager` | Loads and manages workspace configuration |
| `WorkspaceConfig` | Complete workspace configuration with dependency resolution |
| `RepoConfig` | Single repository configuration |
| `SuggestionRule` | Keyword-to-repository mapping rules |

### Type Aliases

| Type | Description |
|------|-------------|
| `RepoName` | Repository name (string) |
| `BranchName` | Branch name (string) |
| `PRNumber` | Pull request number (integer) |
| `RepoType` | Literal: "library", "framework", "deployment", "research" |
| `MergeMethod` | Literal: "squash", "merge", "rebase" |

### Protocols

| Protocol | Description |
|----------|-------------|
| `GitOperationsProtocol` | Interface for git operations (status, branch, push, pull) |
| `GitHubOperationsProtocol` | Interface for GitHub operations (PR creation, merge) |

### Exceptions

| Exception | When Raised |
|-----------|-------------|
| `GitWeaveError` | Base exception for all gitweave errors |
| `WorkspaceError` | Workspace structure or state issues |
| `ConfigError` | Configuration file issues |
| `GitError` | Git operation failures |
| `GitHubError` | GitHub API/CLI issues |
| `ValidationError` | Input validation failures |

## Configuration Management

### ConfigManager

The `ConfigManager` class is responsible for locating the workspace root and loading configuration from `registry.yaml`.

```python
from gitweave.core import ConfigManager

# Auto-detect workspace root from current directory
config_manager = ConfigManager()

# Or specify workspace root explicitly
config_manager = ConfigManager(workspace_root=Path("/path/to/workspace"))

# Load configuration
config = config_manager.load_registry()

# Get repository paths
repos_path = config_manager.get_repos_path()      # /workspace/repos/
repo_path = config_manager.get_repo_path("my-repo")  # /workspace/repos/my-repo/

# Force reload from disk
config = config_manager.reload()

# Check workspace validity
is_valid = config_manager.is_valid_workspace()
```

### WorkspaceConfig

The `WorkspaceConfig` class holds all configuration data and provides dependency resolution capabilities.

```python
from gitweave.core import WorkspaceConfig

# Access repository information
config.repo_names           # ['shared-lib', 'api-service', 'ml-models']
config.primary_repos        # ['shared-lib']
config.repos['api-service'] # RepoConfig object

# Get specific repository
repo = config.get_repo("api-service")  # Raises KeyError if not found

# Dependency resolution
deps = config.get_dependencies("api-service")  # {'shared-lib'}
dependents = config.get_dependents("shared-lib")  # {'api-service', 'ml-models'}

# Topological sort (dependencies first)
ordered = config.topological_sort()  # ['shared-lib', 'api-service', 'ml-models'] (dependencies first)
ordered = config.topological_sort(["api-service", "shared-lib"])  # Partial sort

# Iterate in dependency order
for repo_config in config.iter_repos_by_dependency():
    print(repo_config.name)

# Keyword index for suggestion engine
config.keyword_index  # {'api': ['api-service'], 'model': ['ml-models'], ...}

# Clear caches after modification
config.clear_cache()
```

### RepoConfig

The `RepoConfig` dataclass represents a single repository's configuration.

```python
from gitweave.core import RepoConfig

# Create repository configuration
repo = RepoConfig(
    name="my-repo",
    url="git@github.com:org/my-repo.git",
    primary=True,
    type="library",
    depends_on=("base-repo",),
    test_command="pytest"
)

# Access properties
repo.name         # "my-repo"
repo.url          # "git@github.com:org/my-repo.git"
repo.primary      # True
repo.type         # "library"
repo.depends_on   # ("base-repo",)
repo.test_command # "pytest"

# Validate Git URL
is_valid, error = RepoConfig.validate_git_url("git@github.com:org/repo.git")
# (True, None)

is_valid, error = RepoConfig.validate_git_url("invalid-url")
# (False, "URL does not match any known Git URL format")
```

Supported URL formats:
- SSH: `git@github.com:org/repo.git`
- HTTPS: `https://github.com/org/repo.git`
- Git protocol: `git://github.com/org/repo.git`
- File protocol: `file:///path/to/repo`
- Absolute paths: `/path/to/repo` or `C:\path\to\repo`

## Type Definitions

The `types.py` module provides strict type definitions for improved static analysis.

### Repository Types

```python
from gitweave.core.types import RepoType, REPO_TYPES, DEFAULT_REPO_TYPE

# RepoType is a Literal type
repo_type: RepoType = "library"  # OK
repo_type: RepoType = "invalid"  # mypy error

# Runtime validation
REPO_TYPES  # ("library", "framework", "deployment", "research")
DEFAULT_REPO_TYPE  # "library"
```

### Merge Methods

```python
from gitweave.core.types import MergeMethod, MERGE_METHODS, DEFAULT_MERGE_METHOD

merge: MergeMethod = "squash"  # OK
MERGE_METHODS  # ("squash", "merge", "rebase")
DEFAULT_MERGE_METHOD  # "squash"
```

### TypedDicts

```python
from gitweave.core.types import CommitLogEntry, PRSummary, StatusCheckRollupItem

# CommitLogEntry for git log results
commit: CommitLogEntry = {
    "hash": "abc12345",
    "author": "Developer",
    "date": "2024-01-15T10:30:00",
    "message": "Add new feature"
}

# PRSummary for PR descriptions
summary: PRSummary = {
    "title": "Add feature",
    "body": "Description of changes"
}
```

## Protocol Interfaces

The `protocols.py` module defines Protocol classes for dependency injection and testability.

### GitOperationsProtocol

```python
from gitweave.core.protocols import GitOperationsProtocol

def sync_repos(git_ops: GitOperationsProtocol, repos: list[str]) -> None:
    """Works with any GitOperationsProtocol implementation."""
    for repo in repos:
        status = git_ops.get_status(repo)
        if not status.is_dirty:
            git_ops.pull(repo)

# Protocol methods include:
# - get_status(repo_name) -> GitStatus
# - get_current_branch(repo_name) -> str
# - has_uncommitted_changes(repo_name) -> bool
# - get_modified_repos() -> list[str]
# - create_branch(repo_name, branch_name, from_branch=None)
# - checkout_branch(repo_name, branch_name)
# - pull(repo_name, remote="origin")
# - push(repo_name, remote="origin", set_upstream=False)
# - fetch(repo_name, remote="origin")
# - clone_repo(url, repo_name, branch=None) -> Path
# - get_diff_summary(repo_name, staged_only=False) -> DiffSummary
# - get_remote_url(repo_name, remote="origin") -> str | None
# - has_remote_branch(repo_name, branch_name, remote="origin") -> bool
# - list_branches(repo_name, include_remote=False) -> list[str]
# - get_commit_log(repo_name, max_count=10, branch=None) -> list[CommitLogEntry]
```

### GitHubOperationsProtocol

```python
from gitweave.core.protocols import GitHubOperationsProtocol

def create_feature_pr(gh_ops: GitHubOperationsProtocol, repo: str, title: str) -> None:
    """Works with any GitHubOperationsProtocol implementation."""
    if gh_ops.check_gh_auth():
        can_create, error = gh_ops.can_create_pr(repo)
        if can_create:
            pr = gh_ops.create_pr(repo, title, "PR description")
            print(f"Created: {pr.url}")

# Protocol methods include:
# - check_gh_auth() -> bool
# - check_gh_installed() -> bool
# - can_create_pr(repo_name) -> tuple[bool, str | None]
# - get_pr_for_branch(repo_name, branch) -> PRInfo | None
# - create_pr(repo_name, title, body, base="main", draft=False) -> PRInfo
# - create_prs_linked(repo_names, title, body, ...) -> dict[str, PRInfo]
# - update_pr_body(repo_name, pr_number, new_body)
# - update_pr_title(repo_name, pr_number, new_title)
# - get_pr_body(repo_name, pr_number) -> str | None
# - get_pr_status(repo_name, pr_number) -> PRInfo | None
# - get_pr_review_status(repo_name, pr_number) -> PRReviewStatus | None
# - get_pr_checks(repo_name, pr_number) -> list[CheckRun]
# - merge_pr(repo_name, pr_number, merge_method="squash", delete_branch=False, auto=False)
```

## Exception Hierarchy

The exception hierarchy provides actionable error messages with suggestions for recovery.

```
GitWeaveError (base)
├── WorkspaceError - workspace structure/state issues
│   └── WorkspaceNotFoundError - no .workspace directory found
├── ConfigError - configuration file issues
│   ├── RegistryNotFoundError - registry.yaml not found
│   ├── InvalidConfigError - invalid configuration data
│   └── CircularDependencyError - circular dependency detected
├── GitError - git operation failures
│   ├── RepositoryNotFoundError - repo path not found
│   ├── BranchNotFoundError - branch doesn't exist
│   ├── CloneError - cloning failed
│   ├── RemoteOperationError - push/pull/fetch failed
│   └── UncommittedChangesError - uncommitted changes blocking operation
├── GitHubError - GitHub API/CLI issues
│   ├── GitHubAuthError - authentication failed
│   ├── GitHubCLINotFoundError - gh CLI not installed
│   ├── PRCreationError - PR creation failed
│   ├── PRUpdateError - PR update failed
│   ├── PRNotFoundError - PR not found
│   ├── MergeBlockedError - merge blocked by reviews/checks
│   └── MergeConflictError - merge conflicts
├── DependencyError - repository dependency issues
│   └── MissingDependencyError - dependency not found
└── ValidationError - validation check failures
```

### Usage Example

```python
from gitweave.core import (
    ConfigManager,
    WorkspaceNotFoundError,
    ConfigError,
    GitError,
)

try:
    config_manager = ConfigManager()
    config = config_manager.load_registry()
except WorkspaceNotFoundError as e:
    print(f"Error: {e.message}")
    print(f"Suggestion: {e.suggestion}")
    # Error: Could not find workspace root (.workspace directory)...
    # Suggestion: how to fix it
except ConfigError as e:
    print(f"Config error: {e.message}")
    print(f"Config path: {e.config_path}")
    print(f"Field: {e.field}")
```

### Creating Custom Exceptions

```python
from gitweave.core import GitWeaveError

raise GitWeaveError(
    message="Operation failed",
    suggestion="Try running with --verbose for more details"
)
```

## Plugin Directory Discovery

The `config.py` module also provides utilities for discovering plugin directories.

```python
from gitweave.core.config import (
    discover_plugin_directories,
    get_builtin_plugins_dir,
    get_user_plugins_dir,
    get_provider_plugins_dir,
    clear_plugin_directories_cache,
)

# Get built-in plugins directory
builtin = get_builtin_plugins_dir()  # gitweave/plugins/

# Get user plugins directory
user = get_user_plugins_dir()  # ~/.gitweave/plugins/

# Get provider-specific plugins directory
github_plugins = get_provider_plugins_dir("github")  # ~/.gitweave/plugins/github/

# Discover all plugin directories in priority order
dirs = discover_plugin_directories(config)
# Priority: built-in > user > GITWEAVE_PLUGIN_PATH > config.plugin_paths

# Clear cached discovery results
clear_plugin_directories_cache()
```

## Environment Variables

| Variable | Description |
|----------|-------------|
| `GITWEAVE_PLUGIN_PATH` | Colon-separated paths for additional plugins |

## Design Principles

1. **Provider-Agnostic**: Core module has no dependencies on specific Git hosting providers
2. **Immutable Repo Settings**: `RepoConfig`, `SuggestionRule` and `QuireSettings` are frozen dataclasses (`WorkspaceConfig` is a plain one)
3. **Protocol-Based Interfaces**: Enables dependency injection and easy testing
4. **Actionable Errors**: All exceptions include suggestions for recovery
5. **Type Safety**: Full mypy strict mode compliance with Literal types

## See Also

- [Main GitWeave Documentation](../README.md)
- [Providers Module](../providers/README.md) - Provider implementations
- [Git Module](../git/README.md) - Git operations implementation
- [Plugins Module](../plugins/README.md) - Plugin system
