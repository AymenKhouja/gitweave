# GitWeave Git Module

**Provider-agnostic Git operations using GitPython.**

The `gitweave.git` module provides a high-level abstraction over GitPython for common git operations. It handles repository management, status checking, branch operations, and remote communication with built-in retry logic for network resilience.

## Module Structure

```
git/
├── __init__.py       # Module exports (GitOperations, GitStatus, DiffSummary)
└── operations.py     # GitOperations class + real git binary discovery (find_real_git, get_real_git)
```

## Quick Reference


| Class | Purpose |
|-------|---------|
| `GitOperations` | Main class for all git operations |
| `GitStatus` | Repository status information dataclass |
| `DiffSummary` | Change statistics dataclass |
| `find_real_git()` | Discover the real git binary (skips gitweave when aliased) |
| `get_real_git()` | Cached version of `find_real_git()` |

### Key Operations

| Method | Description |
|--------|-------------|
| `clone_repo()` | Clone a repository |
| `get_status()` | Get repository status |
| `get_current_branch()` | Get current branch name |
| `has_uncommitted_changes()` | Check for uncommitted changes |
| `get_modified_repos()` | List repos with changes |
| `create_branch()` | Create and checkout new branch |
| `checkout_branch()` | Checkout existing branch |
| `pull()` | Pull from remote |
| `push()` | Push to remote |
| `fetch()` | Fetch from remote |
| `get_diff_summary()` | Get change statistics |
| `get_commit_log()` | Get recent commits |
| `find_real_git()` | Find real git binary on PATH, skipping self when aliased |
| `get_real_git()` | Cached wrapper around `find_real_git()` |

## GitOperations Class

The `GitOperations` class is the primary interface for git operations across your workspace.

### Initialization

```python
from pathlib import Path
from gitweave.git import GitOperations

# Initialize with workspace root
git_ops = GitOperations(Path("/path/to/workspace"))

# Access paths
git_ops.workspace_root  # Path to workspace root
git_ops.repos_dir       # Path to repos/ directory
```

### Repository Status

```python
# Get status
status = git_ops.get_status("my-repo")

print(f"Branch: {status.current_branch}")
print(f"Dirty: {status.is_dirty}")
print(f"Ahead: {status.ahead}, Behind: {status.behind}")
print(f"Untracked: {status.untracked_files}")
print(f"Modified: {status.modified_files}")
print(f"Staged: {status.staged_files}")

# Quick checks
branch = git_ops.get_current_branch("my-repo")
has_changes = git_ops.has_uncommitted_changes("my-repo")

# Find all repos with changes
modified_repos = git_ops.get_modified_repos()
# ['repo1', 'repo3'] - sorted alphabetically
```

### Branch Operations

```python
# Create and checkout new branch
git_ops.create_branch("my-repo", "feature/new-feature")

# Create from specific base branch
git_ops.create_branch("my-repo", "feature/new-feature", from_branch="develop")

# Checkout existing branch
git_ops.checkout_branch("my-repo", "main")

# Checkout remote branch (creates local tracking branch)
git_ops.checkout_branch("my-repo", "feature/remote-branch")

# List branches
branches = git_ops.list_branches("my-repo")
# ['develop', 'feature/x', 'main']

branches = git_ops.list_branches("my-repo", include_remote=True)
# ['develop', 'main', 'origin/develop', 'origin/main']
```

### Remote Operations

All remote operations include automatic retry with exponential backoff for transient network errors.

```python
# Pull from remote
git_ops.pull("my-repo")                    # From origin
git_ops.pull("my-repo", remote="upstream") # From specific remote

# Push to remote
git_ops.push("my-repo")                    # To origin
git_ops.push("my-repo", set_upstream=True) # Push and set upstream
git_ops.push("my-repo", remote="backup")   # To specific remote

# Fetch updates
git_ops.fetch("my-repo")                   # From origin
git_ops.fetch("my-repo", remote="upstream") # From specific remote

# Check remote URL
url = git_ops.get_remote_url("my-repo")
# "git@github.com:org/my-repo.git"

url = git_ops.get_remote_url("my-repo", remote="upstream")
# None (if upstream doesn't exist)

# Check if branch exists on remote
exists = git_ops.has_remote_branch("my-repo", "feature/x")
# True/False
```

### Clone Repository

```python
# Clone a new repository
path = git_ops.clone_repo(
    url="git@github.com:org/new-repo.git",
    repo_name="new-repo"
)
# Returns: Path("/workspace/repos/new-repo")

# Clone with specific branch
path = git_ops.clone_repo(
    url="git@github.com:org/repo.git",
    repo_name="repo",
    branch="develop"
)
```

### Diff and History

```python
# Get change summary
diff = git_ops.get_diff_summary("my-repo")
print(f"Files changed: {diff.files_changed}")
print(f"Insertions: +{diff.insertions}")
print(f"Deletions: -{diff.deletions}")
print(f"Changed files: {diff.files}")

# Get only staged changes
diff = git_ops.get_diff_summary("my-repo", staged_only=True)

# Get commit log
commits = git_ops.get_commit_log("my-repo")
for commit in commits:
    print(f"{commit['hash']}: {commit['message']} ({commit['author']})")

# Limit commits and specify branch
commits = git_ops.get_commit_log("my-repo", max_count=5, branch="develop")
```

## Data Classes

### GitStatus

```python
from gitweave.git import GitStatus

@dataclass(slots=True)
class GitStatus:
    repo_name: str           # Repository name
    current_branch: str      # Current branch (or commit hash if detached)
    is_dirty: bool           # Has uncommitted changes
    untracked_files: list[str]  # Untracked file paths
    modified_files: list[str]   # Modified but unstaged files
    staged_files: list[str]     # Staged file paths
    ahead: int               # Commits ahead of tracking branch
    behind: int              # Commits behind tracking branch
    has_remote: bool         # Has a remote configured
```

### DiffSummary

```python
from gitweave.git import DiffSummary

@dataclass(slots=True)
class DiffSummary:
    repo_name: str           # Repository name
    files_changed: int       # Number of files changed
    insertions: int          # Lines inserted
    deletions: int           # Lines deleted
    files: list[str]         # List of changed file paths
```

## Git Binary Discovery

The `find_real_git()` and `get_real_git()` functions support the git pass-through feature by locating the real git binary, even when gitweave is aliased as `git`.

```python
from gitweave.git.operations import find_real_git, get_real_git

# Find real git binary (scans PATH, skips self)
git_path = find_real_git()  # e.g., "/usr/bin/git"

# Cached version (only scans PATH once)
git_path = get_real_git()   # Same result, cached

# Override via environment variable
# export GITWEAVE_GIT_PATH=/usr/local/bin/git
git_path = find_real_git()  # Returns env var value
```

**How it works:**
1. Checks `GITWEAVE_GIT_PATH` environment variable first
2. Scans `PATH` for `git` executables
3. Skips any candidate that resolves to the same path as `sys.argv[0]` (avoiding recursion when aliased)
4. Raises `GitBinaryNotFoundError` if no valid git binary found
5. Result is cached by `get_real_git()` for subsequent calls

## Error Handling

The git module uses the exception hierarchy from `gitweave.core`.

```python
from gitweave.git import GitOperations
from gitweave.core import (
    RepositoryNotFoundError,
    BranchNotFoundError,
    CloneError,
    RemoteOperationError,
    GitError,
)

git_ops = GitOperations(workspace_root)

try:
    git_ops.checkout_branch("my-repo", "nonexistent-branch")
except BranchNotFoundError as e:
    print(f"Branch not found: {e.branch_name}")
    print(f"Suggestion: {e.suggestion}")

try:
    git_ops.push("my-repo")
except RemoteOperationError as e:
    print(f"Operation failed: {e.operation}")
    print(f"Reason: {e.reason}")
    print(f"Suggestion: {e.suggestion}")

try:
    git_ops.clone_repo("https://invalid-url.com/repo.git", "repo")
except CloneError as e:
    print(f"Clone failed for: {e.url}")
    print(f"Reason: {e.reason}")
```

### Exception Types

| Exception | When Raised |
|-----------|-------------|
| `RepositoryNotFoundError` | Repository path doesn't exist |
| `BranchNotFoundError` | Branch doesn't exist in repository |
| `CloneError` | Repository cloning failed |
| `RemoteOperationError` | Push/pull/fetch operation failed |
| `GitError` | General git operation failure |
| `GitBinaryNotFoundError` | Real git binary not found on PATH (pass-through) |

## Retry Logic

Remote operations automatically retry on transient network errors using exponential backoff.

```python
# Default retry configuration:
# - max_attempts: 3
# - initial_delay: 1.0 second
# - backoff_multiplier: 2.0
# - retried_exceptions: ConnectionError, TimeoutError, OSError, GitCommandError

# Retry sequence:
# Attempt 1 -> failure -> wait 1s
# Attempt 2 -> failure -> wait 2s
# Attempt 3 -> failure -> raise exception
```

The retry logic is implemented using the `@retry_on_network_error` decorator from `gitweave.utils`.

## Protocol Compliance

`GitOperations` implements `GitOperationsProtocol` from `gitweave.core.protocols`, enabling dependency injection and testing.

```python
from gitweave.core.protocols import GitOperationsProtocol
from gitweave.git import GitOperations

# Type checking confirms protocol compliance
git_ops: GitOperationsProtocol = GitOperations(workspace_root)

# Functions can accept the protocol for flexibility
def sync_workspace(git_ops: GitOperationsProtocol) -> None:
    for repo in ["repo1", "repo2"]:
        git_ops.pull(repo)
```

## Low-Level Access

For advanced use cases, you can access the underlying GitPython `Repo` object:

```python
from git import Repo

git_ops = GitOperations(workspace_root)

# Get GitPython Repo object
repo: Repo = git_ops.get_repo("my-repo")

# Now use GitPython directly
commits = list(repo.iter_commits("main", max_count=10))
config = repo.config_reader()
```

## Thread Safety

`GitOperations` is **not thread-safe**. Each thread should create its own instance:

```python
import threading
from gitweave.git import GitOperations

def worker(repo_name: str) -> None:
    # Each thread creates its own instance
    git_ops = GitOperations(workspace_root)
    status = git_ops.get_status(repo_name)
    # ...

threads = [
    threading.Thread(target=worker, args=(repo,))
    for repo in ["repo1", "repo2", "repo3"]
]
```

## Examples

### Sync All Repositories

```python
from gitweave.git import GitOperations
from gitweave.core import ConfigManager

config_manager = ConfigManager()
config = config_manager.load_registry()
git_ops = GitOperations(config_manager.workspace_root)

for repo_name in config.repo_names:
    print(f"Syncing {repo_name}...")
    try:
        git_ops.fetch(repo_name)
        git_ops.pull(repo_name)
        print(f"  {repo_name}: OK")
    except Exception as e:
        print(f"  {repo_name}: FAILED - {e}")
```

### Create Feature Branch Across Repos

```python
def create_feature_branch(
    git_ops: GitOperations,
    repos: list[str],
    branch_name: str,
    base_branch: str = "main"
) -> dict[str, bool]:
    """Create feature branch across multiple repositories."""
    results = {}

    for repo in repos:
        try:
            # Ensure we're up to date
            git_ops.fetch(repo)

            # Create and checkout branch
            git_ops.create_branch(repo, branch_name, from_branch=base_branch)
            results[repo] = True
        except Exception as e:
            print(f"Failed to create branch in {repo}: {e}")
            results[repo] = False

    return results
```

### Report Workspace Status

```python
def print_workspace_status(git_ops: GitOperations, repos: list[str]) -> None:
    """Print formatted status for all repositories."""
    from rich.table import Table
    from rich.console import Console

    console = Console()
    table = Table(title="Workspace Status")
    table.add_column("Repository")
    table.add_column("Branch")
    table.add_column("Status")
    table.add_column("Ahead/Behind")

    for repo in repos:
        status = git_ops.get_status(repo)

        status_str = "Clean"
        if status.is_dirty:
            changes = []
            if status.staged_files:
                changes.append(f"+{len(status.staged_files)} staged")
            if status.modified_files:
                changes.append(f"~{len(status.modified_files)} modified")
            if status.untracked_files:
                changes.append(f"?{len(status.untracked_files)} untracked")
            status_str = ", ".join(changes)

        ahead_behind = f"+{status.ahead}/-{status.behind}" if status.has_remote else "N/A"

        table.add_row(repo, status.current_branch, status_str, ahead_behind)

    console.print(table)
```

## See Also

- [Main GitWeave Documentation](../README.md)
- [Core Module](../core/README.md) - Protocols and exceptions
- [Utils Module](../utils/README.md) - Retry utilities
- [GitPython Documentation](https://gitpython.readthedocs.io/)
