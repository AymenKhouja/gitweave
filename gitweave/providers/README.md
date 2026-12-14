# GitWeave Providers Module

**Abstraction layer for multiple Git hosting providers.**

The `gitweave.providers` module provides a provider-agnostic abstraction layer that allows GitWeave to work with multiple Git hosting platforms (GitHub, GitLab, Bitbucket, etc.) through a unified interface. Each provider implements common protocols while maintaining provider-specific functionality.

## Module Structure

```
providers/
├── __init__.py          # Module exports and built-in provider registration
├── base.py              # Protocol definitions for providers and data types
├── registry.py          # ProviderRegistry singleton and auto-detection
└── github/              # GitHub provider implementation
    ├── __init__.py      # GitHub provider exports
    ├── provider.py      # GitHubProvider class (ProviderPlugin)
    ├── operations.py    # GitHubOperations class (ProviderOperationsProtocol)
    ├── data_types.py    # PRInfo, ReviewInfo, CheckRun, PRReviewStatus
    └── plugins/         # GitHub-specific PR command plugins
        ├── __init__.py
        ├── shared.py    # Shared utilities for plugins
        ├── pr_create.py
        ├── pr_list.py
        ├── pr_merge.py
        ├── pr_open.py
        ├── pr_checks.py
        ├── pr_review.py
        ├── pr_review_status.py
        ├── pr_describe.py
        └── pr_edit.py
```

## Quick Reference

### Protocols

| Protocol | Purpose |
|----------|---------|
| `ProviderPlugin` | Provider plugin interface |
| `ProviderOperationsProtocol` | Provider operations interface |
| `PRInfoProtocol` | Basic PR/MR information |
| `ReviewInfoProtocol` | Individual review information |
| `CheckRunProtocol` | CI/CD check run information |
| `PRReviewStatusProtocol` | Review status |

### Registry Functions

| Function | Description |
|----------|-------------|
| `get_provider_registry()` | Get the global registry singleton |
| `register_provider(provider)` | Register a provider plugin |
| `get_provider(name)` | Get provider by name |
| `detect_provider_from_url(url)` | Auto-detect provider from URL |

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│                    ProviderRegistry                         │
│  ┌─────────────┐ ┌─────────────┐ ┌─────────────────────┐   │
│  │   GitHub    │ │   GitLab    │ │     Bitbucket       │   │
│  │  Provider   │ │  Provider   │ │     Provider        │   │
│  └──────┬──────┘ └──────┬──────┘ └──────────┬──────────┘   │
└─────────┼───────────────┼───────────────────┼──────────────┘
          │               │                   │
          v               v                   v
┌─────────────────────────────────────────────────────────────┐
│              ProviderOperationsProtocol                     │
│  - check_authenticated()    - get_pr_for_branch()          │
│  - create_pr()              - get_pr_review_status()       │
│  - create_prs_linked()      - merge_pr()                   │
│  - list_prs()               - close_pr()                   │
└─────────────────────────────────────────────────────────────┘
          │               │                   │
          v               v                   v
   GitHub CLI (gh)   GitLab CLI (glab)   Bitbucket API
```

## Using the Provider System

### Auto-Detection

The provider is automatically detected from repository remote URLs:

```python
from gitweave.providers import get_provider_registry

registry = get_provider_registry()

# Detect from URL
provider = registry.detect_from_url("git@github.com:org/repo.git")
print(provider.display_name)  # "GitHub"

# Detect from repository
provider = registry.detect_from_repo(workspace_root, "my-repo")
```

### Getting a Provider

```python
from gitweave.providers import get_provider

# Get by name
github = get_provider("github")
print(github.name)          # "github"
print(github.display_name)  # "GitHub"
print(github.url_patterns)  # Regex patterns for matching URLs
```

### Creating Operations

```python
from pathlib import Path
from gitweave.providers import get_provider

provider = get_provider("github")
ops = provider.create_operations(Path("/workspace"))

# Check authentication
if ops.check_authenticated():
    print("Authenticated with GitHub")

# Create PR
pr = ops.create_pr("my-repo", "Add feature", "Description")
print(f"Created PR: {pr.url}")
```

### Cross-Linked PRs

The signature GitWeave feature - create PRs across multiple repos with automatic linking:

```python
from gitweave.providers import get_provider

provider = get_provider("github")
ops = provider.create_operations(workspace_root)

# Create cross-linked PRs in dependency order
prs = ops.create_prs_linked(
    repo_names=["shared-lib", "api-service", "ml-models"],
    title="Add new feature",
    body="Implements feature X across all repos",
    pr_template=config.pr_template,
    draft=False
)

for repo, pr in prs.items():
    print(f"{repo}: {pr.url}")
```

## Provider Protocols

### ProviderPlugin

The main protocol for provider plugins:

```python
from gitweave.providers import ProviderPlugin

class MyProvider:
    """Custom provider implementation."""

    @property
    def name(self) -> str:
        return "my-provider"

    @property
    def display_name(self) -> str:
        return "My Provider"

    @property
    def url_patterns(self) -> list[str]:
        return [r"myprovider\.com"]

    def create_operations(self, workspace_root: Path) -> ProviderOperationsProtocol:
        return MyProviderOperations(workspace_root)

    def get_cli_group(self) -> click.Group | None:
        return None

    def get_pr_commands(self) -> click.Group:
        return self._create_pr_group()

    def load_plugins(self, plugin_paths=None) -> None:
        pass

    def get_plugin_registry(self) -> object:
        return self._registry

    def initialize(self) -> None:
        pass

    def cleanup(self) -> None:
        pass
```

### ProviderOperationsProtocol

The protocol for provider operations:

```python
from gitweave.providers.base import ProviderOperationsProtocol

class MyProviderOperations:
    """Operations implementation."""

    def __init__(self, workspace_root: Path) -> None:
        self.workspace_root = workspace_root
        self.repos_dir = workspace_root / "repos"

    def check_authenticated(self) -> bool:
        """Check authentication status."""
        ...

    def check_cli_installed(self) -> bool:
        """Check if CLI is installed."""
        ...

    def can_create_pr(self, repo_name: str) -> tuple[bool, str | None]:
        """Pre-validate PR creation."""
        ...

    def create_pr(self, repo_name: str, title: str, body: str,
                  base: str = "main", draft: bool = False) -> PRInfoProtocol:
        """Create a pull/merge request."""
        ...

    def create_prs_linked(self, repo_names: Sequence[str], title: str, body: str,
                          pr_template: str | None = None, base: str = "main",
                          draft: bool = False) -> dict[str, PRInfoProtocol]:
        """Create cross-linked PRs."""
        ...

    def get_pr_for_branch(self, repo_name: str, branch: str) -> PRInfoProtocol | None:
        """Get PR for a branch."""
        ...

    def get_pr_status(self, repo_name: str, pr_number: int) -> PRInfoProtocol | None:
        """Get PR status."""
        ...

    def get_pr_review_status(self, repo_name: str, pr_number: int) -> PRReviewStatusProtocol | None:
        """Get review status."""
        ...

    def list_prs(self, repo_name: str, state: str = "open",
                 limit: int = 30) -> Sequence[PRInfoProtocol]:
        """List PRs."""
        ...

    def update_pr_body(self, repo_name: str, pr_number: int, new_body: str) -> None:
        """Update PR body."""
        ...

    def update_pr_title(self, repo_name: str, pr_number: int, new_title: str) -> None:
        """Update PR title."""
        ...

    def get_pr_body(self, repo_name: str, pr_number: int) -> str | None:
        """Get PR body."""
        ...

    def close_pr(self, repo_name: str, pr_number: int) -> None:
        """Close PR without merging."""
        ...

    def merge_pr(self, repo_name: str, pr_number: int,
                 merge_method: str = "squash", delete_branch: bool = False,
                 auto: bool = False) -> None:
        """Merge a PR."""
        ...
```

### Data Protocols

```python
from gitweave.providers.base import PRInfoProtocol, ReviewInfoProtocol, CheckRunProtocol

# PRInfoProtocol - Basic PR information
# Properties: repo, number, url, title, state

# ReviewInfoProtocol - Individual review
# Properties: author, state, submitted_at

# CheckRunProtocol - CI/CD check
# Properties: name, status, conclusion, details_url

# PRReviewStatusProtocol - Status
# Properties: pr_info, review_decision, reviews, mergeable,
#             checks_passing, checks, num_approvals,
#             num_changes_requested, num_comments
```

## GitHub Provider

The built-in GitHub provider uses the `gh` CLI for all operations.

### Prerequisites

```bash
# Install GitHub CLI
# macOS:
brew install gh

# Ubuntu/Debian:
sudo apt install gh

# Authenticate
gh auth login
```

### Usage

```python
from gitweave.providers.github import GitHubProvider, GitHubOperations

# Provider
provider = GitHubProvider()
print(provider.name)  # "github"

# Operations
ops = GitHubOperations(workspace_root)

# Check status
ops.check_cli_installed()   # True if gh is available
ops.check_authenticated()   # True if authenticated

# PR operations
pr = ops.create_pr("my-repo", "Title", "Body")
status = ops.get_pr_review_status("my-repo", pr.number)

print(f"Approvals: {status.num_approvals}")
print(f"Checks passing: {status.checks_passing}")
print(f"Mergeable: {status.mergeable}")
```

### Data Types

```python
from gitweave.providers.github import PRInfo, ReviewInfo, CheckRun, PRReviewStatus

# PRInfo dataclass
pr: PRInfo
pr.repo       # "my-repo"
pr.number     # 42
pr.url        # "https://github.com/org/my-repo/pull/42"
pr.title      # "Add feature"
pr.state      # "OPEN"

# ReviewInfo dataclass
review: ReviewInfo
review.author       # "reviewer"
review.state        # "APPROVED"
review.submitted_at # "2024-01-15T10:30:00Z"

# CheckRun dataclass
check: CheckRun
check.name        # "pytest"
check.status      # "COMPLETED"
check.conclusion  # "SUCCESS"
check.details_url # "https://..."

# PRReviewStatus dataclass
status: PRReviewStatus
status.pr_info                 # PRInfo
status.review_decision         # "APPROVED"
status.reviews                 # list[ReviewInfo]
status.mergeable               # "MERGEABLE"
status.checks_passing          # True
status.checks                  # list[CheckRun]
status.num_approvals           # 2
status.num_changes_requested   # 0
status.num_comments            # 1
```

### GitHub PR Commands

The GitHub provider includes built-in PR commands:

| Command | Description |
|---------|-------------|
| `pr create` | Create cross-linked PRs |
| `pr list` | List open PRs |
| `pr describe` | Show PR details |
| `pr edit` | Edit PR title/body |
| `pr merge` | Merge PRs |
| `pr open` | Open PR in browser |
| `pr checks` | Show CI/CD checks |
| `pr review-status` | Show review status |
| `pr review-tui` | Interactive review TUI |

## Provider Registry

The `ProviderRegistry` manages provider plugins using the singleton pattern.

### Registration

```python
from gitweave.providers import register_provider, get_provider_registry

# Register a provider
register_provider(MyProvider())

# Or use registry directly
registry = get_provider_registry()
registry.register(MyProvider())

# Force replace existing provider
registry.register(MyProvider(), force=True)
```

### Retrieval and Detection

```python
registry = get_provider_registry()

# Get by name
provider = registry.get("github")

# Get default provider
default = registry.default

# Set default
registry.set_default("github")

# List all providers
names = registry.names  # ["github"]

# Check existence
"github" in registry  # True

# Auto-detect from URL
provider = registry.detect_from_url("git@github.com:org/repo.git")

# Auto-detect from repository remote
provider = registry.detect_from_repo(workspace_root, "my-repo")
```

### Thread Safety

The registry is thread-safe for all operations:

```python
import threading

def register_in_thread():
    registry = get_provider_registry()
    # Thread-safe registration
    registry.register(MyProvider(), force=True)

threads = [threading.Thread(target=register_in_thread) for _ in range(10)]
for t in threads:
    t.start()
for t in threads:
    t.join()
```

## Creating a Custom Provider

### Step 1: Define Data Types

```python
from dataclasses import dataclass

@dataclass
class MyMRInfo:
    repo: str
    number: int
    url: str
    title: str
    state: str
```

### Step 2: Implement Operations

```python
class MyProviderOperations:
    def __init__(self, workspace_root: Path) -> None:
        self.workspace_root = workspace_root
        self.repos_dir = workspace_root / "repos"

    def check_authenticated(self) -> bool:
        # Check if authenticated with provider
        return self._check_auth()

    def check_cli_installed(self) -> bool:
        # Check if CLI tool is installed
        return self._check_cli()

    def create_pr(self, repo_name: str, title: str, body: str,
                  base: str = "main", draft: bool = False) -> MyMRInfo:
        # Create merge request
        result = self._api_call(...)
        return MyMRInfo(...)

    # ... implement other required methods
```

### Step 3: Implement Provider Plugin

```python
class MyProvider:
    @property
    def name(self) -> str:
        return "my-provider"

    @property
    def display_name(self) -> str:
        return "My Provider"

    @property
    def url_patterns(self) -> list[str]:
        return [r"myprovider\.com"]

    def create_operations(self, workspace_root: Path) -> MyProviderOperations:
        return MyProviderOperations(workspace_root)

    def get_pr_commands(self) -> click.Group:
        @click.group()
        def pr():
            """MR commands for My Provider."""
            pass

        # Add commands...
        return pr

    # ... implement other methods
```

### Step 4: Register the Provider

```python
from gitweave.providers import register_provider

register_provider(MyProvider())
```

## Plugin System

Each provider manages its own plugin system for extending PR commands.

### Plugin Locations

```
# Built-in plugins
gitweave/providers/github/plugins/pr_*.py

# User plugins
~/.gitweave/plugins/github/pr_*.py

# Environment plugins
$GITWEAVE_PLUGIN_PATH/github/pr_*.py
```

### Loading Plugins

```python
provider = GitHubProvider()

# Load plugins from default locations
provider.load_plugins()

# Load with custom paths
provider.load_plugins(plugin_paths=[Path("/custom/plugins")])

# Get PR commands with plugins
pr_group = provider.get_pr_commands()
```

## See Also

- [Main GitWeave Documentation](../README.md)
- [Core Module](../core/README.md) - Base protocols
- [Plugins Module](../plugins/README.md) - Plugin infrastructure
- [CLI Module](../cli/README.md) - Command-line interface
