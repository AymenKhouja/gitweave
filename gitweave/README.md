# GitWeave

**Multi-repository workflow orchestration with automatic cross-linked PR creation.**

GitWeave is a Python library and CLI tool designed to simplify development across multiple interdependent Git repositories. It provides unified operations for branching, committing, pushing, and creating pull requests across your entire workspace, with automatic bidirectional PR linking based on dependency relationships.

## Key Features

- **Unified Workspace Management** - Treat multiple repositories as a single workspace with shared branches and synchronized operations
- **Automatic Cross-Linked PRs** - Create pull requests across all modified repositories with automatic bidirectional links in dependency order
- **Intelligent Repository Suggestions** - Analyze task descriptions to recommend which repositories need changes
- **Provider-Agnostic Architecture** - Extensible plugin system supporting multiple Git providers (GitHub, with GitLab/Bitbucket planned)
- **Typed** - Type hints throughout, with Protocol-based interfaces for testing
- **Git Pass-Through** - Any git command GitWeave doesn't define itself runs across all repos. With `alias git=gitweave`, `git` stays plain git inside a workspace's repos and outside a workspace (there, only `setup`, `pr`, `wiki` and `suggest` run GitWeave); `gw` is a short alias

## Architecture Overview

```
gitweave/
├── core/           # Provider-agnostic abstractions (config, types, protocols, exceptions)
├── cli/            # Command-line interface using Click (GitWeaveGroup pass-through)
│   ├── commands/   # Individual CLI commands (setup, status, branch, commit, wiki, etc.)
│   ├── pr_router.py # Routes `gitweave pr` to the active provider's commands
│   └── helpers.py  # Pass-through engine, command classification, error handling
├── git/            # Git operations using GitPython
├── providers/      # Git hosting provider implementations
│   └── github/     # GitHub provider with PR operations
│       └── plugins/# GitHub-specific PR command plugins
├── plugins/        # Generic plugin infrastructure
├── integrations/   # Optional quire wiki, PR descriptions and reviewer suggestions
├── utils/          # Utility functions (retry logic, etc.)
└── detector.py     # Repository suggestion engine
```

### Component Relationships

```
┌─────────────────────────────────────────────────────────────────┐
│                          CLI Layer                               │
│  ┌─────────┐ ┌────────┐ ┌────────┐ ┌──────────┐ ┌───────────┐  │
│  │  setup  │ │ status │ │ branch │ │  commit  │ │ pr create │  │
│  └────┬────┘ └───┬────┘ └───┬────┘ └────┬─────┘ └─────┬─────┘  │
└───────┼──────────┼──────────┼───────────┼─────────────┼────────┘
        │          │          │           │             │
        v          v          v           v             v
┌─────────────────────────────────────────────────────────────────┐
│                      Core Abstractions                          │
│  ┌──────────────┐ ┌────────────────┐ ┌────────────────────┐    │
│  │ ConfigManager│ │ GitOperations  │ │ GitHubOperations   │    │
│  │  Protocol    │ │    Protocol    │ │     Protocol       │    │
│  └──────────────┘ └────────────────┘ └────────────────────┘    │
└───────────────────────────────────────────────────────────────┘
        │                   │                     │
        v                   v                     v
┌───────────────┐   ┌───────────────┐   ┌───────────────────────┐
│  Workspace    │   │ GitPython     │   │ Provider System       │
│  registry.yaml│   │ Operations    │   │ (GitHub, GitLab, etc.)│
└───────────────┘   └───────────────┘   └───────────────────────┘
```

## Installation

```bash
# Install from GitHub
pip install git+https://github.com/AymenKhouja/gitweave.git

# Or, from a clone, in development mode
pip install -e .

# Verify installation
gitweave --version
```

### Prerequisites

- Python 3.12 or higher
- Git installed and configured
- GitHub CLI (`gh`), logged in with `gh auth login`, for the `pr` commands only - [Install guide](https://cli.github.com/)

## Quick Start

### 1. Set Up a Workspace

Make an empty folder. It becomes the workspace root.

```bash
mkdir my-workspace && cd my-workspace
mkdir .workspace
```

Describe your repositories in `.workspace/registry.yaml`:

```yaml
repos:
  shared-lib:
    url: git@github.com:myorg/shared-lib.git
    type: library
    primary: true

  api-service:
    url: git@github.com:myorg/api-service.git
    type: deployment
    depends_on: [shared-lib]

  ml-models:
    url: git@github.com:myorg/ml-models.git
    type: deployment
    depends_on: [shared-lib]

suggestion_rules:
  - keywords: [api, endpoint, service]
    repos: [api-service]
  - keywords: [model, training, inference]
    repos: [ml-models]
```

Then clone every repository into `repos/`:

```bash
gitweave setup -y
```

Without `-y`, `setup` sees the existing `.workspace/` folder and asks before going on.
Other options: `--workspace-dir` (default: the current folder) and `--registry <file>`
(copy a registry from elsewhere into `.workspace/`).

### 2. Check Workspace Status

```bash
gitweave status
```

Shows the current branch, uncommitted changes, and ahead/behind status for all repositories.

### 3. Create a Feature Branch

```bash
gitweave branch feature/new-feature
```

Creates the branch in every repository (`--repos a,b` limits it). `branch`, `commit` and
`push` ask for confirmation; pass `-y` to skip it (useful for scripts and agents).

### 4. Make Changes and Commit

```bash
# Edit files across repositories...

gitweave commit -m "Add new feature" -a
```

`commit` only touches repos with uncommitted changes. Its `-a` runs `git add -A`, so it also
adds untracked files, unlike `git commit -a`.

### 5. Push and Create Cross-Linked PRs

```bash
gitweave push -u
gitweave pr create --title "Add new feature" --body "Implements feature X"
```

GitWeave automatically:
- Creates PRs in dependency order (shared-lib first, then api-service and ml-models)
- Adds cross-reference links in each PR body

## CLI Commands

| Command | Description |
|---------|-------------|
| `gitweave setup` | Create the workspace folders and clone repositories |
| `gitweave status` | Show status across all repositories |
| `gitweave diff` | Show changes summary |
| `gitweave sync` | Pull latest changes from all remotes |
| `gitweave branch <name>` | Create branch in all repos |
| `gitweave checkout <branch>` | Switch to branch in all repos |
| `gitweave commit -m <msg> [-a]` | Commit in repos with changes |
| `gitweave push [-u]` | Push repos with unpushed commits |
| `gitweave pr create` | Create cross-linked PRs |
| `gitweave pr list` | List open PRs |
| `gitweave pr merge` | Merge PRs in dependency order |
| `gitweave suggest <task>` | Get repository recommendations |
| `gitweave wiki build` / `view` / `ask` | Optional wiki of the repos, built by quire |
| `gitweave <git-cmd> [args]` | Run any git command across all repos (pass-through) |
| `gitweave help <cmd>` | Show git's man-page help for any command |
| `gw <any-command>` | Short alias for `gitweave` (identical behavior) |

## Module Reference

### `gitweave.core`

Provider-agnostic core abstractions including:

- **`ConfigManager`** - Loads and manages workspace configuration from `registry.yaml`
- **`WorkspaceConfig`** - Parsed configuration with dependency resolution (a plain dataclass; `RepoConfig` and `QuireSettings` are frozen)
- **`GitOperationsProtocol`** - Interface for git operations
- **`GitHubOperationsProtocol`** - Interface for GitHub operations
- **Exception hierarchy** - Actionable error messages with suggestions

```python
from gitweave import ConfigManager, WorkspaceConfig

config_manager = ConfigManager()
config = config_manager.load_registry()
print(config.repo_names)  # ['shared-lib', 'api-service', 'ml-models']
```

### `gitweave.git`

Git operations using GitPython:

- **`GitOperations`** - High-level git operations (clone, status, branch, commit, push, pull)
- **`GitStatus`** - Repository status information
- **`DiffSummary`** - Change statistics

```python
from gitweave.git import GitOperations
from pathlib import Path

git_ops = GitOperations(Path("/path/to/workspace"))
status = git_ops.get_status("my-repo")
print(f"Branch: {status.current_branch}, Dirty: {status.is_dirty}")
```

### `gitweave.providers`

Provider abstraction layer for multiple Git hosting platforms:

- **`ProviderPlugin`** - Protocol for provider plugins
- **`ProviderOperationsProtocol`** - Protocol for provider operations
- **`ProviderRegistry`** - Registry for managing providers
- **GitHub provider** - Full implementation for GitHub

```python
from gitweave.providers import get_provider, ProviderPlugin

provider = get_provider("github")
ops = provider.create_operations(workspace_root)
```

### `gitweave.plugins`

Extensible plugin system for PR commands:

- **`PRCommandPlugin`** - Protocol for PR command plugins
- **`BasePRCommandPlugin`** - Base class for convenience
- **`PluginLoader`** - Discovery and loading of plugins
- **`PluginRegistry`** - Plugin management

```python
from gitweave.plugins import BasePRCommandPlugin
import click

class MyPlugin(BasePRCommandPlugin):
    @property
    def name(self) -> str:
        return "my-command"

    @property
    def description(self) -> str:
        return "My custom PR command"

    def create_command(self) -> click.Command:
        @click.command()
        def my_cmd():
            print("Hello from my plugin!")
        return my_cmd
```

### `gitweave.detector`

Repository suggestion engine:

- **`RepoSuggestionEngine`** - Analyzes task descriptions to suggest repositories
- **`Suggestion`** - Suggestion with confidence score and reasoning

```python
from gitweave.detector import RepoSuggestionEngine

engine = RepoSuggestionEngine(config)
suggestions = engine.suggest("fix authentication bug in API")
for s in suggestions:
    print(s)  # e.g. "api-service (100%): keyword: api"
```

### Pass-Through Engine (`gitweave.cli.helpers`, `gitweave.git.operations`)

Git pass-through execution and command classification:

- **`find_real_git()` / `get_real_git()`** (in `gitweave.git.operations`) - Discovers the real git binary, avoiding recursive calls when aliased as `git`. Supports `GITWEAVE_GIT_PATH` env override
- **`is_destructive_command()`** - Detects destructive commands (`reset --hard`, `clean -f`, `push --force`, etc.) for confirmation prompts
- **`is_interactive_command()`** - Detects interactive commands (`rebase -i`, `add -p`, `mergetool`) for sequential per-repo execution
- **`run_git_in_repos()`** - Executes git commands across multiple repos with three modes: TTY (colored headers), pipe (`[repo]` label lines unless `label=False`), and interactive (one repo at a time)
- **`print_passthrough_summary()`** - Shows failure summary table when any repo fails
- **`PassthroughResult`** - Dataclass capturing per-repo command results

```python
from gitweave.cli.helpers import run_git_in_repos, is_destructive_command
from gitweave.git.operations import get_real_git

# Check if a command is destructive
is_destructive_command(["reset", "--hard"])  # True
is_destructive_command(["log"])              # False

# Run git command across repos
results = run_git_in_repos(
    git_binary=get_real_git(),
    git_args=["log", "--oneline", "-5"],
    repos=["shared-lib", "api-service"],
    repos_dir=workspace_root / "repos",
    console=console,
)
```

## Configuration

### Workspace Configuration (`registry.yaml`)

```yaml
version: "1.0"

repos:
  repo-name:
    url: git@github.com:org/repo.git    # Required: Git URL
    type: library                        # Optional: library|framework|deployment|research
    primary: true                        # Optional: Mark as primary repository
    depends_on: [other-repo]            # Optional: Dependencies
    test_command: pytest                 # Optional: Test command

suggestion_rules:
  - keywords: [keyword1, keyword2]
    repos: [repo1, repo2]

pr_template: |
  ## Summary
  {description}

  ## Related PRs
  {related_prs}

plugin_paths:
  - /path/to/custom/plugins
```

### Environment Variables

| Variable | Description |
|----------|-------------|
| `GITWEAVE_DEBUG` | Enable debug mode with detailed tracebacks |
| `GITWEAVE_PLUGIN_PATH` | Colon-separated paths for custom plugins |
| `GITWEAVE_GIT_PATH` | Override path to the real git binary (for pass-through) |

## Extending GitWeave

### Custom Provider

```python
from pathlib import Path
from gitweave.providers import ProviderPlugin, register_provider

class MyProvider:
    @property
    def name(self) -> str:
        return "my-provider"

    @property
    def display_name(self) -> str:
        return "My Git Provider"

    @property
    def url_patterns(self) -> list[str]:
        return [r"myprovider\\.com"]

    def create_operations(self, workspace_root: Path):
        return MyProviderOperations(workspace_root)

    # ... implement other required methods

register_provider(MyProvider())
```

### Custom PR Command Plugin

Place custom plugins in `~/.gitweave/plugins/` or set `GITWEAVE_PLUGIN_PATH`:

```python
# ~/.gitweave/plugins/pr_stats.py
from gitweave.plugins import BasePRCommandPlugin
import click

class StatsPlugin(BasePRCommandPlugin):
    @property
    def name(self) -> str:
        return "stats"

    @property
    def description(self) -> str:
        return "Show PR statistics"

    def create_command(self) -> click.Command:
        @click.command()
        def stats():
            # Implementation
            pass
        return stats

# Plugin auto-discovered as 'gitweave pr stats'
plugin = StatsPlugin()
```

## Error Handling

GitWeave provides actionable error messages with suggestions:

```python
from gitweave import ConfigManager
from gitweave.core.exceptions import WorkspaceNotFoundError

try:
    config_manager = ConfigManager()
    config = config_manager.load_registry()
except WorkspaceNotFoundError as e:
    print(e.message)      # "Could not find workspace root..."
    print(e.suggestion)   # how to fix it
```

## Development

### Running Tests

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=gitweave

# Type checking
mypy gitweave --strict
```

### Code Quality

```bash
# Format code
black gitweave

# Lint
ruff check gitweave
```

## License

MIT License - See LICENSE file for details.

## Related Documentation

- [Core Module Documentation](core/README.md)
- [CLI Module Documentation](cli/README.md)
- [Git Module Documentation](git/README.md)
- [Providers Module Documentation](providers/README.md)
- [Plugins Module Documentation](plugins/README.md)
- [Utils Module Documentation](utils/README.md)
